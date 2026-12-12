"use client";

import { useState } from "react";

import type { Contact, GroupCreatePayload, GroupResponse } from "@/lib/messenger-api";

type Props = {
  contacts: Contact[];
  onCreate: (payload: GroupCreatePayload) => Promise<GroupResponse>;
  onCreated: (group: GroupResponse) => void;
};

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "Unable to create this group.";
}

export function GroupCreator({ contacts, onCreate, onCreated }: Props) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [memberIds, setMemberIds] = useState<number[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function close() {
    if (busy) return;
    setOpen(false);
    setError(null);
  }

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const group = await onCreate({ name: name.trim(), description: description.trim() || undefined, member_ids: memberIds });
      setName("");
      setDescription("");
      setMemberIds([]);
      setOpen(false);
      onCreated(group);
    } catch (caught) {
      setError(errorText(caught));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" onClick={() => setOpen(true)} className="rounded-lg border border-[#34424c] px-2.5 py-1.5 text-xs font-medium text-[#c1d2df] hover:bg-[#263543]">
        Create group
      </button>
      {open ? (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) close(); }}>
          <section role="dialog" aria-modal="true" aria-labelledby="create-group-title" className="max-h-[90dvh] w-full max-w-md overflow-y-auto rounded-2xl border border-[#34424c] bg-[#151d24] p-5 shadow-2xl">
            <div className="mb-4 flex items-center justify-between gap-4">
              <h2 id="create-group-title" className="text-base font-semibold text-[#e7edf2]">Create a group</h2>
              <button type="button" onClick={close} aria-label="Close" className="rounded-lg px-2 py-1 text-[#9caab4] hover:bg-[#263543]">✕</button>
            </div>
            <form onSubmit={(event) => void submit(event)} className="space-y-4">
              <label className="block text-xs font-medium text-[#aebbc4]">Group name
                <input autoFocus required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} className="mt-1.5 h-10 w-full rounded-lg border border-[#34424c] bg-[#1c262e] px-3 text-sm text-white outline-none focus:border-[#5688ef]" />
              </label>
              <label className="block text-xs font-medium text-[#aebbc4]">Description <span className="font-normal text-[#71808b]">(optional)</span>
                <textarea maxLength={500} rows={2} value={description} onChange={(event) => setDescription(event.target.value)} className="mt-1.5 w-full resize-none rounded-lg border border-[#34424c] bg-[#1c262e] px-3 py-2 text-sm text-white outline-none focus:border-[#5688ef]" />
              </label>
              <fieldset className="max-h-52 overflow-y-auto rounded-lg border border-[#2c3943] p-3">
                <legend className="px-1 text-xs font-medium text-[#aebbc4]">Select contacts</legend>
                {contacts.length ? contacts.map((contact) => (
                  <label key={contact.user_id} className="flex cursor-pointer items-center gap-3 rounded-md px-2 py-2 hover:bg-[#202b34]">
                    <input type="checkbox" checked={memberIds.includes(contact.user_id)} onChange={(event) => setMemberIds((ids) => event.target.checked ? [...ids, contact.user_id] : ids.filter((id) => id !== contact.user_id))} className="accent-[#3a76f0]" />
                    <span className="min-w-0"><span className="block truncate text-sm text-[#e7edf2]">{contact.display_name}</span><span className="text-xs text-[#84939e]">@{contact.username}</span></span>
                  </label>
                )) : <p className="px-2 py-3 text-xs text-[#84939e]">Add contacts before creating a group.</p>}
              </fieldset>
              {error ? <p role="alert" className="text-xs text-[#ff9b9b]">{error}</p> : null}
              <div className="flex justify-end gap-2">
                <button type="button" onClick={close} disabled={busy} className="rounded-lg px-3 py-2 text-sm text-[#aebbc4] hover:bg-[#263543]">Cancel</button>
                <button type="submit" disabled={busy || !name.trim() || !memberIds.length} className="rounded-lg bg-[#3a76f0] px-4 py-2 text-sm font-medium text-white disabled:opacity-50">{busy ? "Creating…" : "Create group"}</button>
              </div>
            </form>
          </section>
        </div>
      ) : null}
    </>
  );
}
