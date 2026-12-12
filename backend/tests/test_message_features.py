import importlib
import asyncio
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from sqlalchemy import create_engine, event, func, select
from sqlalchemy.orm import Session, sessionmaker


class MessageFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.database = importlib.import_module("app.core.database")
        cls.models = importlib.import_module("app.models")
        cls.api = importlib.import_module("app.api.messages")
        cls.conversations_api = importlib.import_module("app.api.conversations")
        cls.engine = create_engine(
            f"sqlite:///{(Path(cls.temp.name) / 'message-features.db').as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls.engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        cls.database.Base.metadata.create_all(cls.engine)
        cls.Session = sessionmaker(autoflush=False, autocommit=False, bind=cls.engine)

    @classmethod
    def tearDownClass(cls):
        cls.engine.dispose()
        cls.temp.cleanup()

    def setUp(self):
        self.api.manager.active.clear()
        with self.Session() as db:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                db.execute(table.delete())
            self.alice = self.models.User(username="alice", display_name="Alice", password_hash="hash")
            self.bob = self.models.User(username="bob", display_name="Bob", password_hash="hash")
            self.eve = self.models.User(username="eve", display_name="Eve", password_hash="hash")
            db.add_all([self.alice, self.bob, self.eve]); db.flush()
            self.direct = self.models.Conversation(conversation_type="direct", creator_id=self.alice.id)
            self.group = self.models.Conversation(conversation_type="group", group_name="Team", creator_id=self.alice.id)
            self.other = self.models.Conversation(conversation_type="direct", creator_id=self.eve.id)
            db.add_all([self.direct, self.group, self.other]); db.flush()
            db.add_all([
                self.models.ConversationMember(conversation_id=self.direct.id, user_id=self.alice.id),
                self.models.ConversationMember(conversation_id=self.direct.id, user_id=self.bob.id),
                self.models.ConversationMember(conversation_id=self.group.id, user_id=self.alice.id),
                self.models.ConversationMember(conversation_id=self.group.id, user_id=self.bob.id),
                self.models.ConversationMember(conversation_id=self.other.id, user_id=self.eve.id),
            ])
            db.commit()
            self.alice_id, self.bob_id, self.eve_id = self.alice.id, self.bob.id, self.eve.id
            self.direct_id, self.group_id, self.other_id = self.direct.id, self.group.id, self.other.id

    @staticmethod
    def run_async(coroutine):
        try:
            coroutine.send(None)
        except StopIteration as completed:
            return completed.value
        raise AssertionError("Local message event unexpectedly suspended")

    def user(self, user_id):
        with self.Session() as db:
            return db.get(self.models.User, user_id)

    def make_message(self, sender_id=None, conversation_id=None, client_id="message-1", content="hello", reply_to=None):
        conversation_id = conversation_id or self.direct_id
        with self.Session() as db:
            payload = {"content": content, "client_message_id": client_id}
            if reply_to is not None:
                payload["reply_to_message_id"] = reply_to
            result = self.run_async(self.api.create_message(
                conversation_id, payload, self.user(sender_id or self.alice_id), db,
            ))
            return int(result["id"])

    def edit(self, conversation_id, message_id, user_id, content):
        with self.Session() as db:
            return self.run_async(self.api.edit_message(
                conversation_id, message_id, {"content": content}, self.user(user_id), db,
            ))

    def delete(self, conversation_id, message_id, user_id):
        with self.Session() as db:
            return self.run_async(self.api.delete_message_for_everyone(
                conversation_id, message_id, self.user(user_id), db,
            ))

    def test_direct_and_group_replies_include_original_and_deleted_tombstone_preview(self):
        original = self.make_message(content="First message")
        reply = self.make_message(sender_id=self.bob_id, client_id="reply-1", content="Answer", reply_to=original)
        with self.Session() as db:
            history = self.api.get_messages(self.direct_id, 50, 0, self.user(self.bob_id), db)
        reply_row = next(item for item in history["messages"] if item["id"] == str(reply))
        self.assertEqual(reply_row["reply_preview"]["content"], "First message")
        self.assertEqual(reply_row["reply_preview"]["sender_name"], "Alice")

        group_original = self.make_message(conversation_id=self.group_id, client_id="group-original", content="Group start")
        group_reply = self.make_message(sender_id=self.bob_id, conversation_id=self.group_id,
                                        client_id="group-reply", content="Group answer", reply_to=group_original)
        self.delete(self.group_id, group_original, self.alice_id)
        with self.Session() as db:
            group_history = self.api.get_messages(self.group_id, 50, 0, self.user(self.bob_id), db)
        group_reply_row = next(item for item in group_history["messages"] if item["id"] == str(group_reply))
        self.assertTrue(group_reply_row["reply_preview"]["deleted"])
        self.assertIsNone(group_reply_row["reply_preview"]["content"])

    def test_reply_to_message_in_another_conversation_is_rejected(self):
        other_message = self.make_message(sender_id=self.eve_id, conversation_id=self.other_id, client_id="outsider-message")
        with self.Session() as db:
            with self.assertRaises(HTTPException) as invalid:
                self.run_async(self.api.create_message(
                    self.direct_id,
                    {"content": "reply", "client_message_id": "bad-reply", "reply_to_message_id": other_message},
                    self.user(self.alice_id), db,
                ))
        self.assertEqual(invalid.exception.status_code, 404)

    def test_edit_preserves_history_and_publishes_only_after_commit(self):
        message_id = self.make_message()
        committed_values = []

        class FakeSocket:
            async def send_json(inner_self, payload):
                with self.Session() as fresh:
                    message = fresh.get(self.models.Message, message_id)
                    committed_values.append((payload["type"], message.content, message.edit_count))

        self.api.manager.active[self.direct_id] = {FakeSocket()}
        edited = self.edit(self.direct_id, message_id, self.alice_id, "corrected")
        self.assertEqual(edited["content"], "corrected")
        self.assertEqual(edited["edit_count"], 1)
        self.assertEqual(edited["edit_history"][0]["content"], "hello")
        self.assertEqual(committed_values, [("message:updated", "corrected", 1)])

    def test_edit_authorization_window_and_ten_edit_limit(self):
        message_id = self.make_message()
        with self.assertRaises(HTTPException) as denied:
            self.edit(self.direct_id, message_id, self.bob_id, "not yours")
        self.assertEqual(denied.exception.status_code, 403)

        for index in range(10):
            self.edit(self.direct_id, message_id, self.alice_id, f"edit {index}")
        with self.assertRaises(HTTPException) as limited:
            self.edit(self.direct_id, message_id, self.alice_id, "edit 11")
        self.assertEqual(limited.exception.status_code, 409)
        with self.Session() as db:
            message = db.get(self.models.Message, message_id)
            message.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
            db.commit()
        with self.assertRaises(HTTPException) as expired:
            self.edit(self.direct_id, message_id, self.alice_id, "late edit")
        self.assertEqual(expired.exception.status_code, 409)

    def test_delete_keeps_message_id_and_receipts_and_is_idempotent(self):
        message_id = self.make_message()
        deleted = self.delete(self.direct_id, message_id, self.alice_id)
        self.assertTrue(deleted["is_deleted"])
        self.assertIsNone(deleted["content"])
        self.delete(self.direct_id, message_id, self.alice_id)
        with self.Session() as db:
            self.assertIsNotNone(db.get(self.models.Message, message_id))
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.MessageReceipt)), 1)
            self.assertEqual(db.scalar(select(func.count()).select_from(self.models.MessageEdit)), 0)

    def test_delete_authorization_and_window(self):
        message_id = self.make_message()
        with self.assertRaises(HTTPException) as denied:
            self.delete(self.direct_id, message_id, self.bob_id)
        self.assertEqual(denied.exception.status_code, 403)
        with self.Session() as db:
            message = db.get(self.models.Message, message_id)
            message.created_at = datetime.now(timezone.utc) - timedelta(hours=25)
            db.commit()
        with self.assertRaises(HTTPException) as expired:
            self.delete(self.direct_id, message_id, self.alice_id)
        self.assertEqual(expired.exception.status_code, 409)

    def test_link_preview_parser_sanitizes_metadata_and_rejects_private_hosts(self):
        from app.core import link_preview

        parser = link_preview._MetadataParser()
        parser.feed('<html><head><meta property="og:title" content="A safe title"><meta property="og:description" content="A description"><meta property="og:image" content="https://example.com/image.png"></head></html>')
        self.assertEqual(parser.title, "A safe title")
        self.assertEqual(parser.description, "A description")
        self.assertFalse(hasattr(parser, "image"))
        self.assertIsNone(asyncio.run(link_preview.fetch_link_preview("look at http://127.0.0.1/test")))

    def test_http_message_schedules_preview_only_after_persistence_and_notifications(self):
        content = "Read https://preview.example/story"
        observed = []

        async def publish(_conversation_id, event):
            with self.Session() as db:
                saved = db.scalar(select(self.models.Message).where(
                    self.models.Message.client_message_id == "http-preview"
                ))
                observed.append((event["type"], saved is not None))

        async def noop(*_args):
            observed.append(("notification", True))

        def schedule(message, scheduled_content):
            self.assertEqual(scheduled_content, content)
            self.assertIsNotNone(message.id)
            observed.append(("schedule", True))

        with patch.object(self.api, "publish_event", publish), \
             patch.object(self.api, "_publish_preview_update", noop), \
             patch.object(self.api, "_publish_unread_updates", noop), \
             patch.object(self.api, "_schedule_link_preview", schedule):
            with self.Session() as db:
                result = self.run_async(self.api.create_message(
                    self.direct_id,
                    {"content": content, "client_message_id": "http-preview"},
                    self.user(self.alice_id),
                    db,
                ))

        self.assertIsNone(result["link_preview"])
        self.assertEqual(observed[-1], ("schedule", True))
        self.assertTrue(all(persisted for _event, persisted in observed))
        self.assertIn(("message:new", True), observed)

    def test_websocket_message_schedules_preview_after_persistence_and_broadcast(self):
        content = "Read https://preview.example/story"
        api = self.api
        test = self

        class Socket:
            headers = {"sec-websocket-protocol": "signal-chat, bearer.test-token"}

            def __init__(self):
                self.sent = []
                self.payloads = [json.dumps({
                    "type": "message",
                    "content": content,
                    "client_message_id": "socket-preview",
                })]

            async def accept(self, subprotocol=None):
                pass

            async def close(self, code=1000, reason=None):
                pass

            async def receive_text(self):
                if self.payloads:
                    return self.payloads.pop(0)
                from starlette.websockets import WebSocketDisconnect
                raise WebSocketDisconnect(code=1000)

            async def send_json(self, event):
                self.sent.append(event)

        socket = Socket()

        def schedule(message, scheduled_content):
            self.assertEqual(scheduled_content, content)
            self.assertTrue(any(event["type"] == "message" for event in socket.sent))
            with self.Session() as db:
                saved = db.scalar(select(self.models.Message).where(
                    self.models.Message.client_message_id == "socket-preview"
                ))
                self.assertIsNotNone(saved)

        with patch.object(api, "SessionLocal", self.Session), \
             patch.object(api, "_authenticate_websocket", return_value=self.user(self.alice_id)), \
             patch.object(api, "_schedule_link_preview", schedule), \
             patch.object(api, "_publish_preview_update", self.run_async_noop), \
             patch.object(api, "_publish_unread_updates", self.run_async_noop):
            self.run_async(api.chat_socket(socket, self.direct_id))

        self.assertTrue(any(event["type"] == "message" for event in socket.sent))

    def test_link_preview_attaches_and_publishes_after_successful_fetch(self):
        content = "Read https://preview.example/story"
        with patch.object(self.api, "_schedule_link_preview", lambda *_args: None):
            message_id = self.make_message(client_id="preview-attach", content=content)
        published = []

        async def publish(_conversation_id, event):
            with self.Session() as db:
                message = db.get(self.models.Message, message_id)
                published.append((event["type"], message.link_preview is not None))

        preview = {
            "url": "https://preview.example/story",
            "domain": "preview.example",
            "title": "Story",
            "description": "Text only",
            "image_url": "https://preview.example/old-thumbnail.png",
        }

        created_sessions = []

        class TrackingSession(Session):
            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.was_closed = False
                created_sessions.append(self)

            def close(self):
                self.was_closed = True
                return super().close()

        background_session_factory = sessionmaker(
            bind=self.engine,
            class_=TrackingSession,
            autoflush=False,
            autocommit=False,
        )
        with patch.object(self.api, "SessionLocal", background_session_factory), \
             patch.object(self.api, "fetch_link_preview", new=AsyncMock(return_value=preview)), \
             patch.object(self.api, "publish_event", publish), \
             patch.object(self.api, "_publish_preview_update", self.run_async_noop):
            asyncio.run(self.api._fetch_and_attach_link_preview(
                message_id, self.direct_id, content, 0,
            ))

        self.assertEqual(published, [("message:preview_updated", True)])
        with self.Session() as db:
            attached = db.get(self.models.Message, message_id).link_preview
        self.assertEqual(attached, {key: value for key, value in preview.items() if key != "image_url"})
        self.assertEqual(len(created_sessions), 1)
        self.assertTrue(created_sessions[0].was_closed)

    def test_obsolete_preview_is_not_attached_after_concurrent_edit_or_delete(self):
        from app.core import link_preview

        for operation in ("edit", "delete"):
            with self.subTest(operation=operation):
                content = f"Read https://preview.example/{operation}"
                with patch.object(self.api, "_schedule_link_preview", lambda *_args: None):
                    message_id = self.make_message(client_id=f"stale-{operation}", content=content)

                async def fetch_then_mutate(_content, operation=operation, message_id=message_id):
                    with self.Session() as db:
                        message = db.get(self.models.Message, message_id)
                        if operation == "edit":
                            message.content = "A newer message version"
                            message.edit_count += 1
                        else:
                            message.content = "Message deleted"
                            message.deleted_at = datetime.now(timezone.utc)
                        db.commit()
                    return {
                        "url": content,
                        "domain": "preview.example",
                        "title": "Old preview",
                        "description": None,
                    }

                published = AsyncMock()
                with patch.object(self.api, "SessionLocal", self.Session), \
                     patch.object(self.api, "fetch_link_preview", fetch_then_mutate), \
                     patch.object(self.api, "publish_event", published):
                    asyncio.run(self.api._fetch_and_attach_link_preview(
                        message_id, self.direct_id, content, 0,
                    ))

                published.assert_not_awaited()
                with self.Session() as db:
                    message = db.get(self.models.Message, message_id)
                    self.assertIsNone(message.link_preview)
                    if operation == "delete":
                        self.assertIsNotNone(message.deleted_at)
                    else:
                        self.assertEqual(message.content, "A newer message version")

    @staticmethod
    async def run_async_noop(*_args):
        return None

    def test_conversation_list_has_database_backed_latest_message_and_tombstone_preview(self):
        self.make_message(sender_id=self.bob_id, client_id="preview-new", content="The latest")
        with self.Session() as db:
            listed = self.conversations_api.list_conversations(self.user(self.alice_id), db)
        direct = next(item for item in listed if item.id == self.direct_id)
        self.assertEqual(direct.last_message.content, "The latest")
        self.assertEqual(direct.last_message.sender_name, "Bob")
        self.delete(self.direct_id, int(direct.last_message.id), self.bob_id)
        with self.Session() as db:
            listed_after_delete = self.conversations_api.list_conversations(self.user(self.alice_id), db)
        deleted_last = next(item for item in listed_after_delete if item.id == self.direct_id).last_message
        self.assertIsNotNone(deleted_last.deleted_at)


class LinkPreviewTimeoutAndTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_dns_timeout_cancels_async_lookup_without_using_worker_threads(self):
        from app.core import link_preview

        cancelled = asyncio.Event()
        to_thread = AsyncMock()

        class SlowResolver:
            def __init__(self, **_kwargs):
                pass

            async def resolve(self, *_args, **_kwargs):
                try:
                    await asyncio.sleep(30)
                finally:
                    cancelled.set()

        with patch.object(link_preview.dns.asyncresolver, "Resolver", SlowResolver), \
             patch.object(link_preview, "FETCH_TIMEOUT_SECONDS", 0.02), \
             patch.object(link_preview.asyncio, "to_thread", to_thread):
            started = asyncio.get_running_loop().time()
            result = await link_preview.fetch_link_preview("https://slow-dns.example/path")
            elapsed = asyncio.get_running_loop().time() - started

        self.assertIsNone(result)
        self.assertLess(elapsed, 0.5)
        self.assertTrue(cancelled.is_set())
        to_thread.assert_not_awaited()

    async def test_http_fetch_timeout_cancels_network_read(self):
        from app.core import link_preview

        cancelled = asyncio.Event()

        async def stalled_read(*_args):
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.set()

        with patch.object(link_preview, "_resolve_public_addresses", new=AsyncMock(return_value=["8.8.8.8"])), \
             patch.object(link_preview, "_read_html", stalled_read), \
             patch.object(link_preview, "FETCH_TIMEOUT_SECONDS", 0.02):
            started = asyncio.get_running_loop().time()
            result = await link_preview.fetch_link_preview("https://fetch-timeout.example/path")
            elapsed = asyncio.get_running_loop().time() - started

        self.assertIsNone(result)
        self.assertLess(elapsed, 0.5)
        self.assertTrue(cancelled.is_set())

    async def test_mixed_public_private_dns_answers_are_rejected(self):
        from app.core import link_preview

        class Record:
            def __init__(self, address):
                self.address = address

        class MixedResolver:
            def __init__(self, **_kwargs):
                pass

            async def resolve(self, _hostname, record_type, **_kwargs):
                class Answer(list):
                    pass
                return Answer([Record("8.8.8.8") if record_type == "A" else Record("127.0.0.1")])

        with patch.object(link_preview.dns.asyncresolver, "Resolver", MixedResolver):
            with self.assertRaises(ValueError):
                await link_preview._resolve_public_addresses("mixed.example")
        for address in (
            "10.0.0.1", "127.0.0.1", "169.254.1.1", "192.0.2.1", "100.64.0.1",
            "::1", "fe80::1", "64:ff9b::7f00:1",
        ):
            with self.subTest(address=address):
                with self.assertRaises(ValueError):
                    link_preview._validate_public_addresses([address])

    async def _read_with_fake_response(self, response: bytes, reader=None):
        from app.core import link_preview

        if reader is None:
            reader = asyncio.StreamReader()
            reader.feed_data(response)
            reader.feed_eof()

        class Writer:
            request = b""

            def __init__(self, sock):
                self.sock = sock

            def write(self, request):
                self.request = request

            async def drain(self):
                pass

            def close(self):
                self.sock.close()

        writer = None
        connections = []
        loop = asyncio.get_running_loop()

        async def connect(_sock, _address):
            return None

        async def open_connection(**_kwargs):
            nonlocal writer
            writer = Writer(_kwargs["sock"])
            connections.append(True)
            return reader, writer

        with patch.object(loop, "sock_connect", connect), \
             patch.object(link_preview.asyncio, "open_connection", open_connection):
            result = await link_preview._read_html(
                "http://example.com/story", "example.com", "8.8.8.8", False,
            )
        return result, connections, writer.request

    async def test_redirect_is_not_followed(self):
        result, connections, request = await self._read_with_fake_response(
            b"HTTP/1.1 302 Found\r\nLocation: http://127.0.0.1/secret\r\nContent-Length: 0\r\n\r\n"
        )
        self.assertIsNone(result)
        self.assertEqual(len(connections), 1)
        self.assertIn(b"GET /story HTTP/1.1", request)

    async def test_malformed_http_status_is_rejected(self):
        with self.assertRaises(ValueError):
            await self._read_with_fake_response(b"not-an-http-status\r\n\r\n")

    async def test_unframed_response_is_read_across_multiple_stream_chunks(self):
        reader = asyncio.StreamReader()
        reader.feed_data(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n")
        reader.feed_eof()
        with patch.object(reader, "read", new=AsyncMock(side_effect=[b"<title>Split ", b"response</title>", b""])):
            result, _connections, _request = await self._read_with_fake_response(b"", reader)
        self.assertEqual(result, b"<title>Split response</title>")

    async def test_valid_chunked_response_is_decoded(self):
        result, _connections, _request = await self._read_with_fake_response(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
            b"7\r\n<title>\r\n8\r\nChunked!\r\n0\r\n\r\n"
        )
        self.assertEqual(result, b"<title>Chunked!")

    async def test_oversized_chunked_response_is_rejected(self):
        from app.core import link_preview

        result, _connections, _request = await self._read_with_fake_response(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
            + f"{link_preview.MAX_HTML_BYTES + 1:x}\r\n".encode()
        )
        self.assertIsNone(result)

    async def test_malformed_chunk_size_is_rejected(self):
        with self.assertRaises(ValueError):
            await self._read_with_fake_response(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
                b"not-hex\r\n"
            )

    async def test_incomplete_chunked_response_is_rejected(self):
        with self.assertRaises(asyncio.IncompleteReadError):
            await self._read_with_fake_response(
                b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
                b"5\r\nab"
            )

    async def test_oversized_response_is_rejected_before_body_read(self):
        from app.core import link_preview

        result, _connections, _request = await self._read_with_fake_response(
            f"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: {link_preview.MAX_HTML_BYTES + 1}\r\n\r\n".encode()
        )
        self.assertIsNone(result)

    async def test_preview_has_text_fields_only_even_if_page_advertises_an_image(self):
        from app.core import link_preview

        html = b'<title>Safe title</title><meta name="description" content="A description"><meta property="og:image" content="https://example.com/tracker.png">'
        with patch.object(link_preview, "_resolve_public_addresses", new=AsyncMock(return_value=["8.8.8.8"])), \
             patch.object(link_preview, "_read_html", new=AsyncMock(return_value=html)):
            preview = await link_preview.fetch_link_preview("https://example.com/story")
        self.assertEqual(set(preview), {"url", "domain", "title", "description"})


if __name__ == "__main__":
    unittest.main()
