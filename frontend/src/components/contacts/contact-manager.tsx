"use client";

import { useEffect, useState } from "react";

import {
  searchUsers,
  type Contact,
  type UserSearchResult,
} from "@/lib/messenger-api";

type ContactManagerProps = {
  contacts: Contact[];
  isLoading: boolean;
  loadError: string | null;
  onRetry: () => void;
  onAddContact: (username: string) => Promise<void>;
  onRemoveContact: (contactId: number) => Promise<void>;
  onStartConversation: (contact: Contact) => Promise<void>;
};

type SearchState = {
  query: string;
  results: UserSearchResult[];
  error: string | null;
};

function getErrorMessage(error: unknown, fallback: string) {
  return error instanceof Error ? error.message : fallback;
}

export function ContactManager({
  contacts,
  isLoading,
  loadError,
  onRetry,
  onAddContact,
  onRemoveContact,
  onStartConversation,
}: ContactManagerProps) {
  const [query, setQuery] = useState("");
  const [searchState, setSearchState] = useState<SearchState | null>(null);
  const [pendingUserId, setPendingUserId] = useState<number | null>(null);
  const [pendingContactId, setPendingContactId] = useState<number | null>(null);
  const [pendingConversationUserId, setPendingConversationUserId] =
    useState<number | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [actionMessage, setActionMessage] = useState<string | null>(null);

  const normalizedQuery = query.trim();

  useEffect(() => {
    if (!normalizedQuery) return;

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => {
      searchUsers(normalizedQuery, controller.signal)
        .then((results) => {
          if (!controller.signal.aborted) {
            setSearchState({ query: normalizedQuery, results, error: null });
          }
        })
        .catch((error: unknown) => {
          if (!controller.signal.aborted) {
            setSearchState({
              query: normalizedQuery,
              results: [],
              error: getErrorMessage(error, "Unable to search users."),
            });
          }
        });
    }, 300);

    return () => {
      window.clearTimeout(timeoutId);
      controller.abort();
    };
  }, [normalizedQuery]);

  async function handleAddContact(user: UserSearchResult) {
    setPendingUserId(user.id);
    setActionError(null);
    setActionMessage(null);
    try {
      await onAddContact(user.username);
      setActionMessage(`${user.display_name} added to your contacts.`);
    } catch (error) {
      setActionError(getErrorMessage(error, "Unable to add this contact."));
    } finally {
      setPendingUserId(null);
    }
  }

  async function handleRemoveContact(contact: Contact) {
    setPendingContactId(contact.id);
    setActionError(null);
    setActionMessage(null);
    try {
      await onRemoveContact(contact.id);
      setActionMessage(`${contact.display_name} removed from your contacts.`);
    } catch (error) {
      setActionError(getErrorMessage(error, "Unable to remove this contact."));
    } finally {
      setPendingContactId(null);
    }
  }

  async function handleStartConversation(contact: Contact) {
    setPendingConversationUserId(contact.user_id);
    setActionError(null);
    setActionMessage(null);
    try {
      await onStartConversation(contact);
      setActionMessage(`Opening your conversation with ${contact.display_name}.`);
    } catch (error) {
      setActionError(getErrorMessage(error, "Unable to start this conversation."));
    } finally {
      setPendingConversationUserId(null);
    }
  }

  const visibleResults =
    searchState?.query === normalizedQuery ? searchState.results : [];
  const searchError =
    searchState?.query === normalizedQuery ? searchState.error : null;
  const isSearching = Boolean(
    normalizedQuery && searchState?.query !== normalizedQuery,
  );

  return (
    <div className="border-b border-[#27333c] px-4 pb-4">
      <label
        htmlFor="user-search"
        className="mb-2 block text-xs font-semibold uppercase tracking-[0.12em] text-[#8e9da8]"
      >
        Find people
      </label>
      <input
        id="user-search"
        type="search"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActionError(null);
          setActionMessage(null);
        }}
        placeholder="Search by username"
        maxLength={50}
        autoComplete="off"
        className="h-10 w-full rounded-xl border border-[#2c3943] bg-[#1c262e] px-3 text-sm text-[#e7edf2] outline-none placeholder:text-[#8695a1] focus:border-[#5688ef] focus:ring-2 focus:ring-[#5688ef]/20"
      />

      {!normalizedQuery && (
        <p className="mt-2 text-xs text-[#84939e]">
          Search by username to find people.
        </p>
      )}

      {normalizedQuery && (
        <div className="mt-2 max-h-36 overflow-y-auto rounded-lg bg-[#111920] p-1">
          {isSearching && (
            <p role="status" className="px-3 py-2 text-xs text-[#9caab4]">
              Searching users…
            </p>
          )}
          {searchError && (
            <p role="alert" className="px-3 py-2 text-xs text-[#ff9b9b]">
              {searchError}
            </p>
          )}
          {!isSearching && !searchError && visibleResults.length === 0 && (
            <p className="px-3 py-2 text-xs text-[#9caab4]">
              No users found.
            </p>
          )}
          {visibleResults.map((user) => {
            const alreadyAdded = contacts.some(
              (contact) => contact.user_id === user.id,
            );
            const isPending = pendingUserId === user.id;

            return (
              <div
                key={user.id}
                className="flex items-center gap-2 rounded-md px-2 py-2"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm text-[#e7edf2]">
                    {user.display_name}
                  </p>
                  <p className="truncate text-xs text-[#8e9da8]">
                    @{user.username}
                  </p>
                </div>
                <button
                  type="button"
                  onClick={() => void handleAddContact(user)}
                  disabled={alreadyAdded || pendingUserId !== null}
                  className="shrink-0 rounded-lg px-2 py-1.5 text-xs font-medium text-[#a9c1ff] hover:bg-[#263543] disabled:cursor-default disabled:text-[#71808b]"
                >
                  {alreadyAdded ? "Added" : isPending ? "Adding…" : "Add"}
                </button>
              </div>
            );
          })}
        </div>
      )}

      {actionError && (
        <p role="alert" className="mt-2 text-xs text-[#ff9b9b]">
          {actionError}
        </p>
      )}
      {actionMessage && (
        <p role="status" className="mt-2 text-xs text-[#9ed8ae]">
          {actionMessage}
        </p>
      )}

      <div className="mt-4 flex items-center justify-between">
        <h2 className="text-xs font-semibold uppercase tracking-[0.12em] text-[#8e9da8]">
          Contacts
        </h2>
        <span className="text-xs text-[#70808c]">{contacts.length}</span>
      </div>

      {isLoading ? (
        <p role="status" className="py-3 text-xs text-[#9caab4]">
          Loading contacts…
        </p>
      ) : loadError ? (
        <div className="py-2">
          <p role="alert" className="text-xs text-[#ff9b9b]">
            {loadError}
          </p>
          <button
            type="button"
            onClick={onRetry}
            className="mt-1 text-xs text-[#a9c1ff] hover:underline"
          >
            Retry
          </button>
        </div>
      ) : contacts.length === 0 ? (
        <p className="py-3 text-xs text-[#9caab4]">
          No contacts yet. Search by username to add someone.
        </p>
      ) : (
        <ul className="mt-1 max-h-28 divide-y divide-[#27333c] overflow-y-auto">
          {contacts.map((contact) => (
            <li
              key={contact.id}
              className="flex items-center gap-2 py-2 pl-1"
            >
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-[#dce4e9]">
                  {contact.display_name}
                </p>
                <p className="truncate text-xs text-[#8e9da8]">
                  @{contact.username}
                </p>
              </div>
              <button
                type="button"
                onClick={() => void handleStartConversation(contact)}
                disabled={pendingConversationUserId !== null}
                className="shrink-0 rounded-lg px-2 py-1.5 text-xs font-medium text-[#a9c1ff] hover:bg-[#263543] disabled:cursor-wait disabled:opacity-60"
              >
                {pendingConversationUserId === contact.user_id
                  ? "Opening…"
                  : "Message"}
              </button>
              <button
                type="button"
                aria-label={`Remove ${contact.display_name} from contacts`}
                onClick={() => void handleRemoveContact(contact)}
                disabled={
                  pendingContactId !== null || pendingConversationUserId !== null
                }
                className="shrink-0 rounded-lg px-2 py-1.5 text-xs text-[#9caab4] hover:bg-[#263543] hover:text-white disabled:cursor-wait disabled:opacity-60"
              >
                {pendingContactId === contact.id ? "Removing…" : "Remove"}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
