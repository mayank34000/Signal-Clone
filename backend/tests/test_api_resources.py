import importlib
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.security import create_access_token


JWT_SECRET = "test-only-secret-key-for-jwt-signing-32bytes"


class ResourceApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary_directory = tempfile.TemporaryDirectory()
        cls.jwt_environment = patch.dict(
            os.environ,
            {"JWT_SECRET_KEY": JWT_SECRET},
        )
        cls.jwt_environment.start()

        cls.database = importlib.import_module("app.core.database")
        cls.models = importlib.import_module("app.models")
        cls.User = cls.models.User
        cls.Contact = cls.models.Contact
        cls.Conversation = cls.models.Conversation
        cls.ConversationMember = cls.models.ConversationMember

        database_path = Path(cls.temporary_directory.name) / "resource-apis.db"
        cls.engine = create_engine(
            f"sqlite:///{database_path.as_posix()}",
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(cls.engine, "connect")
        def enable_foreign_keys(connection, _):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        cls.database.Base.metadata.create_all(bind=cls.engine)
        cls.SessionLocal = sessionmaker(
            autoflush=False,
            autocommit=False,
            bind=cls.engine,
        )

        cls.app = FastAPI()
        users_router = importlib.import_module("app.api.users").router
        contacts_router = importlib.import_module("app.api.contacts").router
        conversations_router = importlib.import_module(
            "app.api.conversations"
        ).router
        cls.app.include_router(users_router)
        cls.app.include_router(contacts_router)
        cls.app.include_router(conversations_router)

        def override_get_db():
            session = cls.SessionLocal()
            try:
                yield session
            finally:
                session.close()

        cls.app.dependency_overrides[cls.database.get_db] = override_get_db
        cls.client = TestClient(cls.app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.app.dependency_overrides.clear()
        cls.engine.dispose()
        cls.temporary_directory.cleanup()
        cls.jwt_environment.stop()

        # Leave later tests free to import routers against their reloaded database models.
        for module_name in (
            "app.api.users",
            "app.api.contacts",
            "app.api.conversations",
            "app.core.dependencies",
        ):
            sys.modules.pop(module_name, None)

        # Later test modules reload the database and need model classes bound to its new Base metadata.
        for module_name in tuple(sys.modules):
            if module_name == "app.models" or module_name.startswith("app.models."):
                sys.modules.pop(module_name, None)

    def setUp(self):
        with self.SessionLocal() as session:
            for table in reversed(self.database.Base.metadata.sorted_tables):
                session.execute(delete(table))
            session.commit()

        self.current_user_id = self.create_user("alice")

    def create_user(self, username: str) -> int:
        with self.SessionLocal() as session:
            user = self.User(
                username=username,
                display_name=username.title(),
                password_hash="test-only-hash",
                avatar_url=f"https://example.test/{username}.png",
            )
            session.add(user)
            session.commit()
            session.refresh(user)
            return user.id

    def create_conversation(
        self,
        member_ids: list[int],
        *,
        conversation_type: str = "direct",
        group_name: str | None = None,
        inactive_member_ids: set[int] | None = None,
        updated_at: datetime | None = None,
    ) -> int:
        inactive_member_ids = inactive_member_ids or set()
        with self.SessionLocal() as session:
            conversation = self.Conversation(
                conversation_type=conversation_type,
                group_name=group_name,
                creator_id=member_ids[0],
            )
            if updated_at is not None:
                conversation.updated_at = updated_at
            session.add(conversation)
            session.flush()

            for index, user_id in enumerate(member_ids):
                session.add(
                    self.ConversationMember(
                        conversation_id=conversation.id,
                        user_id=user_id,
                        role="owner" if index == 0 else "member",
                        left_at=(
                            datetime.now(timezone.utc)
                            if user_id in inactive_member_ids
                            else None
                        ),
                    )
                )

            session.commit()
            return conversation.id

    def token_for(self, user_id: int | None = None) -> str:
        return create_access_token(str(user_id or self.current_user_id))

    def auth_headers(self, user_id: int | None = None) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token_for(user_id)}"}

    def assert_safe_user_payload(self, payload: dict):
        self.assertNotIn("password", payload)
        self.assertNotIn("password_hash", payload)

    def test_user_search_matches_partial_username_without_case_sensitivity(self):
        self.create_user("aliceander")
        self.create_user("ALICE-FRIEND")
        self.create_user("bob")

        response = self.client.get(
            "/api/users/search",
            params={"q": "LiCe"},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            {user["username"] for user in response.json()},
            {"aliceander", "ALICE-FRIEND"},
        )
        for user in response.json():
            self.assert_safe_user_payload(user)

    def test_user_search_excludes_current_user(self):
        self.create_user("alice-other")

        response = self.client.get(
            "/api/users/search",
            params={"q": "alice"},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn(
            self.current_user_id,
            {user["id"] for user in response.json()},
        )

    def test_user_search_rejects_blank_and_overlong_queries(self):
        for query in ("   ", "a" * 51):
            with self.subTest(query=query[:5]):
                response = self.client.get(
                    "/api/users/search",
                    params={"q": query},
                    headers=self.auth_headers(),
                )
                self.assertEqual(response.status_code, 422)

    def test_user_search_is_limited_to_twenty_results(self):
        for index in range(25):
            self.create_user(f"match-{index:02d}")

        response = self.client.get(
            "/api/users/search",
            params={"q": "match"},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 20)

    def test_user_search_requires_authentication(self):
        response = self.client.get("/api/users/search", params={"q": "alice"})
        self.assertEqual(response.status_code, 401)

    def test_contact_creation_is_directional_and_returns_safe_user_fields(self):
        target_user_id = self.create_user("bob")

        response = self.client.post(
            "/api/contacts",
            json={"username": "bob"},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["user_id"], target_user_id)
        self.assertEqual(payload["username"], "bob")
        self.assert_safe_user_payload(payload)

        other_contacts = self.client.get(
            "/api/contacts",
            headers=self.auth_headers(target_user_id),
        )
        self.assertEqual(other_contacts.status_code, 200)
        self.assertEqual(other_contacts.json(), [])

        with self.SessionLocal() as session:
            contact = session.get(self.Contact, payload["id"])
            self.assertEqual(contact.owner_id, self.current_user_id)
            self.assertEqual(contact.contact_user_id, target_user_id)

    def test_contact_list_returns_only_owned_contacts(self):
        bob_id = self.create_user("bob")
        cara_id = self.create_user("cara")
        with self.SessionLocal() as session:
            session.add_all(
                [
                    self.Contact(
                        owner_id=self.current_user_id,
                        contact_user_id=bob_id,
                    ),
                    self.Contact(owner_id=cara_id, contact_user_id=bob_id),
                ]
            )
            session.commit()

        response = self.client.get("/api/contacts", headers=self.auth_headers())

        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(response.json()), 1)
        self.assertEqual(response.json()[0]["user_id"], bob_id)
        self.assert_safe_user_payload(response.json()[0])

    def test_duplicate_contact_is_rejected(self):
        self.create_user("bob")
        headers = self.auth_headers()
        self.client.post("/api/contacts", json={"username": "bob"}, headers=headers)

        response = self.client.post(
            "/api/contacts",
            json={"username": "bob"},
            headers=headers,
        )

        self.assertEqual(response.status_code, 409)

    def test_contact_creation_rejects_self_and_unknown_users(self):
        self_response = self.client.post(
            "/api/contacts",
            json={"username": "alice"},
            headers=self.auth_headers(),
        )
        unknown_response = self.client.post(
            "/api/contacts",
            json={"username": "missing"},
            headers=self.auth_headers(),
        )

        self.assertEqual(self_response.status_code, 400)
        self.assertEqual(unknown_response.status_code, 404)

    def test_contact_creation_does_not_accept_owner_id(self):
        self.create_user("bob")
        response = self.client.post(
            "/api/contacts",
            json={"username": "bob", "owner_id": 999},
            headers=self.auth_headers(),
        )
        self.assertEqual(response.status_code, 422)

    def test_contact_can_be_deleted_by_its_owner(self):
        bob_id = self.create_user("bob")
        with self.SessionLocal() as session:
            contact = self.Contact(
                owner_id=self.current_user_id,
                contact_user_id=bob_id,
            )
            session.add(contact)
            session.commit()
            contact_id = contact.id

        response = self.client.delete(
            f"/api/contacts/{contact_id}",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 204)
        with self.SessionLocal() as session:
            self.assertIsNone(session.get(self.Contact, contact_id))

    def test_user_cannot_delete_another_users_contact(self):
        bob_id = self.create_user("bob")
        cara_id = self.create_user("cara")
        with self.SessionLocal() as session:
            contact = self.Contact(owner_id=bob_id, contact_user_id=cara_id)
            session.add(contact)
            session.commit()
            contact_id = contact.id

        response = self.client.delete(
            f"/api/contacts/{contact_id}",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 404)
        with self.SessionLocal() as session:
            self.assertIsNotNone(session.get(self.Contact, contact_id))

    def test_contact_endpoints_require_authentication(self):
        self.assertEqual(self.client.get("/api/contacts").status_code, 401)
        self.assertEqual(
            self.client.post("/api/contacts", json={"username": "bob"}).status_code,
            401,
        )
        self.assertEqual(self.client.delete("/api/contacts/1").status_code, 401)

    def test_conversation_list_includes_only_active_memberships(self):
        bob_id = self.create_user("bob")
        cara_id = self.create_user("cara")
        active_id = self.create_conversation([self.current_user_id, bob_id])
        self.create_conversation(
            [self.current_user_id, cara_id],
            inactive_member_ids={self.current_user_id},
        )
        self.create_conversation([bob_id, cara_id])

        response = self.client.get(
            "/api/conversations",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [active_id])
        self.assertEqual(response.json()[0]["member_count"], 2)
        self.assertEqual(response.json()[0]["other_participant"]["user_id"], bob_id)

    def test_conversation_list_is_ordered_by_recent_activity(self):
        bob_id = self.create_user("bob")
        now = datetime.now(timezone.utc)
        older_id = self.create_conversation(
            [self.current_user_id, bob_id],
            updated_at=now - timedelta(days=1),
        )
        newer_id = self.create_conversation(
            [self.current_user_id, bob_id],
            updated_at=now,
        )

        response = self.client.get(
            "/api/conversations",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["id"] for item in response.json()], [newer_id, older_id])

    def test_conversation_details_require_active_membership(self):
        bob_id = self.create_user("bob")
        group_id = self.create_conversation(
            [self.current_user_id, bob_id],
            conversation_type="group",
            group_name="Friends",
        )

        response = self.client.get(
            f"/api/conversations/{group_id}",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["group_name"], "Friends")
        self.assertEqual(response.json()["member_count"], 2)

    def test_members_endpoint_returns_only_active_members(self):
        bob_id = self.create_user("bob")
        cara_id = self.create_user("cara")
        conversation_id = self.create_conversation(
            [self.current_user_id, bob_id, cara_id],
            conversation_type="group",
            group_name="Friends",
            inactive_member_ids={cara_id},
        )

        response = self.client.get(
            f"/api/conversations/{conversation_id}/members",
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        members = response.json()
        self.assertEqual({member["user_id"] for member in members}, {self.current_user_id, bob_id})
        for member in members:
            self.assert_safe_user_payload(member)

    def test_former_member_cannot_access_conversation_or_members(self):
        bob_id = self.create_user("bob")
        conversation_id = self.create_conversation(
            [self.current_user_id, bob_id],
            inactive_member_ids={self.current_user_id},
        )
        headers = self.auth_headers()

        details = self.client.get(
            f"/api/conversations/{conversation_id}",
            headers=headers,
        )
        members = self.client.get(
            f"/api/conversations/{conversation_id}/members",
            headers=headers,
        )

        self.assertEqual(details.status_code, 404)
        self.assertEqual(members.status_code, 404)
        self.assertEqual(details.json()["detail"], members.json()["detail"])

    def test_nonmember_cannot_access_an_existing_conversation_or_members(self):
        bob_id = self.create_user("bob")
        cara_id = self.create_user("cara")
        conversation_id = self.create_conversation([bob_id, cara_id])
        headers = self.auth_headers()

        details = self.client.get(
            f"/api/conversations/{conversation_id}",
            headers=headers,
        )
        members = self.client.get(
            f"/api/conversations/{conversation_id}/members",
            headers=headers,
        )

        self.assertEqual(details.status_code, 404)
        self.assertEqual(members.status_code, 404)
        self.assertEqual(details.json()["detail"], "Conversation not found")
        self.assertEqual(details.json()["detail"], members.json()["detail"])

    def test_nonexistent_conversation_returns_not_found(self):
        details = self.client.get(
            "/api/conversations/999999",
            headers=self.auth_headers(),
        )
        members = self.client.get(
            "/api/conversations/999999/members",
            headers=self.auth_headers(),
        )

        self.assertEqual(details.status_code, 404)
        self.assertEqual(members.status_code, 404)
        self.assertEqual(details.json()["detail"], members.json()["detail"])

    def test_conversation_endpoints_require_authentication(self):
        self.assertEqual(self.client.get("/api/conversations").status_code, 401)
        self.assertEqual(self.client.get("/api/conversations/1").status_code, 401)
        self.assertEqual(
            self.client.get("/api/conversations/1/members").status_code,
            401,
        )

    def test_direct_conversation_creation_adds_owner_and_exactly_two_members(self):
        target_user_id = self.create_user("bob")
        with self.SessionLocal() as session:
            session.add(
                self.Contact(
                    owner_id=self.current_user_id,
                    contact_user_id=target_user_id,
                )
            )
            session.commit()

        response = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": target_user_id},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 201)
        payload = response.json()
        self.assertEqual(payload["conversation_type"], "direct")
        self.assertIsNone(payload["group_name"])
        self.assertEqual(payload["member_count"], 2)
        self.assertEqual(payload["other_participant"]["user_id"], target_user_id)

        with self.SessionLocal() as session:
            conversation = session.get(self.Conversation, payload["id"])
            memberships = session.scalars(
                select(self.ConversationMember).where(
                    self.ConversationMember.conversation_id == payload["id"]
                )
            ).all()
            self.assertEqual(conversation.creator_id, self.current_user_id)
            self.assertEqual(
                {member.user_id for member in memberships},
                {self.current_user_id, target_user_id},
            )
            self.assertEqual(len(memberships), 2)
            self.assertTrue(all(member.left_at is None for member in memberships))
            self.assertEqual(
                next(
                    member.role
                    for member in memberships
                    if member.user_id == self.current_user_id
                ),
                "owner",
            )
            self.assertEqual(
                (conversation.direct_user_low_id, conversation.direct_user_high_id),
                tuple(sorted((self.current_user_id, target_user_id))),
            )

    def test_direct_conversation_requires_target_to_be_a_contact(self):
        target_user_id = self.create_user("bob")

        response = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": target_user_id},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 403)
        with self.SessionLocal() as session:
            self.assertEqual(session.scalars(select(self.Conversation)).all(), [])
            self.assertEqual(
                session.scalars(select(self.ConversationMember)).all(),
                [],
            )

    def test_direct_conversation_rejects_nonexistent_and_self_targets(self):
        missing = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": 999999},
            headers=self.auth_headers(),
        )
        self_target = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": self.current_user_id},
            headers=self.auth_headers(),
        )

        self.assertEqual(missing.status_code, 404)
        self.assertEqual(self_target.status_code, 400)
        with self.SessionLocal() as session:
            self.assertEqual(session.scalars(select(self.Conversation)).all(), [])

    def test_direct_conversation_returns_existing_active_conversation(self):
        target_user_id = self.create_user("bob")
        with self.SessionLocal() as session:
            session.add(
                self.Contact(
                    owner_id=self.current_user_id,
                    contact_user_id=target_user_id,
                )
            )
            session.commit()
        existing_id = self.create_conversation(
            [self.current_user_id, target_user_id]
        )

        response = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": target_user_id},
            headers=self.auth_headers(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["id"], existing_id)
        with self.SessionLocal() as session:
            self.assertEqual(
                len(session.scalars(select(self.Conversation)).all()),
                1,
            )
            existing = session.get(self.Conversation, existing_id)
            self.assertEqual(
                (existing.direct_user_low_id, existing.direct_user_high_id),
                tuple(sorted((self.current_user_id, target_user_id))),
            )

    def test_direct_conversation_endpoints_require_authentication(self):
        response = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": 1},
        )
        self.assertEqual(response.status_code, 401)

    def test_direct_conversation_request_rejects_creator_identity(self):
        target_user_id = self.create_user("bob")
        response = self.client.post(
            "/api/conversations/direct",
            json={
                "target_user_id": target_user_id,
                "creator_id": target_user_id,
            },
            headers=self.auth_headers(),
        )
        self.assertEqual(response.status_code, 422)

    def test_new_direct_conversation_appears_in_list_and_member_results(self):
        target_user_id = self.create_user("bob")
        with self.SessionLocal() as session:
            session.add(
                self.Contact(
                    owner_id=self.current_user_id,
                    contact_user_id=target_user_id,
                )
            )
            session.commit()

        created = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": target_user_id},
            headers=self.auth_headers(),
        )
        conversation_id = created.json()["id"]

        conversations = self.client.get(
            "/api/conversations",
            headers=self.auth_headers(),
        )
        members = self.client.get(
            f"/api/conversations/{conversation_id}/members",
            headers=self.auth_headers(),
        )

        self.assertEqual(conversations.status_code, 200)
        self.assertEqual([item["id"] for item in conversations.json()], [conversation_id])
        self.assertEqual(members.status_code, 200)
        self.assertEqual(
            {member["user_id"] for member in members.json()},
            {self.current_user_id, target_user_id},
        )

    def test_direct_pair_database_constraint_prevents_duplicates(self):
        target_user_id = self.create_user("bob")
        low_user_id, high_user_id = sorted((self.current_user_id, target_user_id))
        with self.SessionLocal() as session:
            session.add_all(
                [
                    self.Conversation(
                        conversation_type="direct",
                        creator_id=self.current_user_id,
                        direct_user_low_id=low_user_id,
                        direct_user_high_id=high_user_id,
                    ),
                    self.Conversation(
                        conversation_type="direct",
                        creator_id=self.current_user_id,
                        direct_user_low_id=low_user_id,
                        direct_user_high_id=high_user_id,
                    ),
                ]
            )
            with self.assertRaises(IntegrityError):
                session.commit()
            session.rollback()

    def test_direct_conversation_creation_rolls_back_if_membership_insert_fails(self):
        target_user_id = self.create_user("bob")
        with self.SessionLocal() as session:
            session.add(
                self.Contact(
                    owner_id=self.current_user_id,
                    contact_user_id=target_user_id,
                )
            )
            session.commit()

        with self.engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TRIGGER fail_direct_member_insert "
                "BEFORE INSERT ON conversation_members "
                "WHEN NEW.role = 'member' "
                "BEGIN SELECT RAISE(ABORT, 'forced test failure'); END"
            )

        response = self.client.post(
            "/api/conversations/direct",
            json={"target_user_id": target_user_id},
            headers=self.auth_headers(),
        )
        with self.engine.begin() as connection:
            connection.exec_driver_sql("DROP TRIGGER fail_direct_member_insert")

        self.assertEqual(response.status_code, 409)
        with self.SessionLocal() as session:
            self.assertEqual(session.scalars(select(self.Conversation)).all(), [])
            self.assertEqual(
                len(session.scalars(select(self.ConversationMember)).all()),
                0,
            )



if __name__ == "__main__":
    unittest.main()
