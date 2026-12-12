"use client";

import { useState } from "react";

import type { Contact, GroupResponse } from "@/lib/messenger-api";

type Props = {
  group: GroupResponse;
  contacts: Contact[];
  currentUserId: string | null;
  onUpdate: (values: { name: string; description: string; avatar_url: string }) => Promise<void>;
  onAddMember: (userId: number) => Promise<void>;
  onRemoveMember: (userId: number) => Promise<void>;
  onChangeRole: (userId: number, role: "admin" | "member") => Promise<void>;
  onLeave: () => Promise<void>;
  onClose: () => void;
};

function errorText(error: unknown) {
  return error instanceof Error ? error.message : "The group change could not be saved.";
}

function avatarStyle(url: string | null): React.CSSProperties | undefined {
  if (!url) return undefined;
  return { backgroundImage: `url(${JSON.stringify(url)})` };
}

export function GroupDetailsPanel({ group, contacts, currentUserId, onUpdate, onAddMember, onRemoveMember, onChangeRole, onLeave, onClose }: Props) {
  const currentMember = group.members.find((member) => String(member.user_id) === currentUserId);
  const isAdmin = currentMember?.role === "admin";
  const [name, setName] = useState(group.name);
  const [description, setDescription] = useState(group.description ?? "");
  const [avatarUrl, setAvatarUrl] = useState(group.avatar_url ?? "");
  const [newMemberId, setNewMemberId] = useState("");
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const activeIds = new Set(group.members.filter((member) => member.active).map((member) => member.user_id));
  const availableContacts = contacts.filter((contact) => !activeIds.has(contact.user_id));

  async function run(key: string, action: () => Promise<void>) {
    setBusyKey(key);
    setError(null);
    try { await action(); } catch (caught) { setError(errorText(caught)); }
    finally { setBusyKey(null); }
  }

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/55" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section role="dialog" aria-modal="true" aria-labelledby="group-details-title" className="flex h-full w-full max-w-md flex-col border-l border-[#34424c] bg-[#151d24] shadow-2xl">
        <header className="flex items-center justify-between border-b border-[#2c3943] px-5 py-4">
          <h2 id="group-details-title" className="text-base font-semibold text-[#e7edf2]">Group information</h2>
          <button type="button" onClick={onClose} aria-label="Close group details" className="rounded-lg px-2 py-1 text-[#9caab4] hover:bg-[#263543]">✕</button>
        </header>
        <div className="min-h-0 flex-1 space-y-5 overflow-y-auto p-5">
          <div className="flex items-center gap-3">
            <div aria-label={group.avatar_url ? `${group.name} group avatar` : undefined} role={group.avatar_url ? "img" : undefined} className="flex size-14 shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#536b83] bg-cover bg-center text-lg font-semibold text-white" style={avatarStyle(group.avatar_url)}>
              {!group.avatar_url ? group.name.slice(0, 2).toUpperCase() : null}
            </div>
            <div className="min-w-0"><p className="truncate text-sm font-semibold text-[#e7edf2]">{group.name}</p><p className="text-xs text-[#91a0ab]">{group.member_count} members</p></div>
          </div>

          {isAdmin ? (
            <form onSubmit={(event) => { event.preventDefault(); void run("metadata", () => onUpdate({ name: name.trim(), description: description.trim(), avatar_url: avatarUrl.trim() })); }} className="space-y-3 rounded-xl border border-[#2c3943] p-4">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#9caab4]">Group details</h3>
              <label className="block text-xs text-[#aebbc4]">Name<input required maxLength={100} value={name} onChange={(event) => setName(event.target.value)} className="mt-1 h-9 w-full rounded-lg border border-[#34424c] bg-[#1c262e] px-3 text-sm text-white" /></label>
              <label className="block text-xs text-[#aebbc4]">Description<textarea maxLength={500} rows={2} value={description} onChange={(event) => setDescription(event.target.value)} className="mt-1 w-full resize-none rounded-lg border border-[#34424c] bg-[#1c262e] px-3 py-2 text-sm text-white" /></label>
              <label className="block text-xs text-[#aebbc4]">Avatar URL<input type="url" maxLength={2048} value={avatarUrl} onChange={(event) => setAvatarUrl(event.target.value)} placeholder="https://…" className="mt-1 h-9 w-full rounded-lg border border-[#34424c] bg-[#1c262e] px-3 text-sm text-white" /></label>
              <button type="submit" disabled={busyKey !== null} className="rounded-lg bg-[#263543] px-3 py-2 text-xs font-medium text-[#c1d2df] disabled:opacity-50">{busyKey === "metadata" ? "Saving…" : "Save details"}</button>
            </form>
          ) : (
            <div className="rounded-xl border border-[#2c3943] p-4"><p className="text-sm text-[#d6e0e7]">{group.description || "No group description."}</p></div>
          )}

          <section>
            <div className="mb-2 flex items-center justify-between"><h3 className="text-xs font-semibold uppercase tracking-wide text-[#9caab4]">Members</h3><span className="text-xs text-[#71808b]">{group.member_count}</span></div>
            <ul className="divide-y divide-[#29353e] rounded-xl border border-[#2c3943] px-3">
              {group.members.filter((member) => member.active).map((member) => {
                const isSelf = String(member.user_id) === currentUserId;
                const isCreator = currentUserId === String(group.created_by);
                const canRemove = isAdmin && (member.role !== "admin" || isCreator);
                return (
                  <li key={member.user_id} className="flex items-center gap-2 py-3">
                    <div aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-[#344652] text-xs font-semibold text-[#d8e3eb]">{member.display_name.slice(0, 2).toUpperCase()}</div>
                    <div className="min-w-0 flex-1"><p className="truncate text-sm text-[#e7edf2]">{member.display_name}{isSelf ? " (you)" : ""}</p><p className="truncate text-xs text-[#84939e]">@{member.username}</p></div>
                    {member.role === "admin" ? <span className="rounded-full border border-[#475b6c] px-2 py-1 text-[10px] font-medium text-[#b9cde0]">Admin</span> : null}
                    {isAdmin && !isSelf && (member.role !== "admin" || isCreator) ? <button type="button" disabled={busyKey !== null} onClick={() => void run(`role-${member.user_id}`, () => onChangeRole(member.user_id, member.role === "admin" ? "member" : "admin"))} className="rounded px-2 py-1 text-[10px] text-[#a9c1ff] hover:bg-[#263543] disabled:opacity-40">{member.role === "admin" ? "Demote" : "Promote"}</button> : null}
                    {canRemove && !isSelf ? <button type="button" disabled={busyKey !== null} onClick={() => void run(`remove-${member.user_id}`, () => onRemoveMember(member.user_id))} className="rounded px-2 py-1 text-[10px] text-[#ffaaaa] hover:bg-[#36272b] disabled:opacity-40">Remove</button> : null}
                  </li>
                );
              })}
            </ul>
          </section>

          {isAdmin && availableContacts.length ? (
            <form onSubmit={(event) => { event.preventDefault(); if (newMemberId) void run("add", () => onAddMember(Number(newMemberId)).then(() => setNewMemberId(""))); }} className="flex gap-2">
              <select aria-label="Choose a contact to add" value={newMemberId} onChange={(event) => setNewMemberId(event.target.value)} className="min-w-0 flex-1 rounded-lg border border-[#34424c] bg-[#1c262e] px-3 py-2 text-sm text-white">
                <option value="">Add a contact…</option>
                {availableContacts.map((contact) => <option key={contact.user_id} value={contact.user_id}>{contact.display_name} (@{contact.username})</option>)}
              </select>
              <button type="submit" disabled={!newMemberId || busyKey !== null} className="rounded-lg bg-[#263543] px-3 py-2 text-xs font-medium text-[#c1d2df] disabled:opacity-40">Add</button>
            </form>
          ) : null}
          {error ? <p role="alert" className="text-xs text-[#ff9b9b]">{error}</p> : null}
          {!isAdmin ? <button type="button" disabled={busyKey !== null} onClick={() => void run("leave", onLeave)} className="w-full rounded-lg border border-[#75454c] px-3 py-2 text-sm text-[#ffb0b0] hover:bg-[#36272b] disabled:opacity-40">{busyKey === "leave" ? "Leaving…" : "Leave group"}</button> : null}
          {isAdmin && currentMember && group.members.filter((member) => member.active && member.role === "admin").length > 1 ? <button type="button" disabled={busyKey !== null} onClick={() => void run("leave", onLeave)} className="w-full rounded-lg border border-[#75454c] px-3 py-2 text-sm text-[#ffb0b0] hover:bg-[#36272b] disabled:opacity-40">Leave group</button> : null}
        </div>
      </section>
    </div>
  );
}
