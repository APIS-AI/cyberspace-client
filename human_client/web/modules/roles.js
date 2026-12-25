import { personName } from '/desk/modules/names.js';


export const CHOICES = [
  ['group.admin', 'Administer'],
  ['group.profile.edit', 'Edit the group'],
  ['group.member.add', 'Invite'],
  ['group.member.remove', 'Remove a member'],
  ['group.role.create', 'Create roles'],
  ['group.role.assign', 'Assign roles'],
  ['room.create', 'Create a room'],
  ['room.edit', 'Edit a room'],
  ['room.delete', 'Delete a room'],
  ['room.mute', 'Mute'],
  ['chat.images.manage', 'Enable or disable chat images on the node'],
  ['room.kick', 'Kick and ban'],
  ['room.join_request_inspect', 'Approve join requests'],
  ['portal.create', 'Create a portal'],
  ['portal.edit', 'Edit a portal'],
  ['portal.delete', 'Delete a portal'],
  ['node.settings.edit', 'Edit the node'],
  ['parcel.return_object_to_owner', "Return someone else's thing"],
];

export function holdsRole(member, role) {
  return member.roles?.some(held => held.role_id === role.role_id) ?? false;
}

export function roleMembers(host, role, members, { change, busy, protectedOwner }) {
  const active = members.filter(m => m.identity_id && m.membership_state === 'active');
  const holders = active.filter(m => holdsRole(m, role));
  const label = role.display_name || role.role_key || role.role_id;
  const heading = document.createElement('h4');
  heading.textContent = `Assigned members (${holders.length})`;
  host.append(heading);
  for (const member of holders) {
    const row = document.createElement('div');
    row.className = 'room-row apis-member';
    const name = document.createElement('span');
    name.textContent = personName(member);
    row.append(name);
    if (change && !role.protected && member.identity_id !== protectedOwner) {
      const remove = document.createElement('button');
      remove.type = 'button';
      remove.className = 'quiet';
      remove.textContent = 'Remove role';
      remove.setAttribute('aria-label', `Remove ${label} from ${name.textContent}`);
      remove.disabled = busy;
      remove.onclick = () => change('unassign', member.identity_id);
      row.append(remove);
    }
    host.append(row);
  }
  if (!change || role.protected) return;
  const row = document.createElement('div');
  row.className = 'ask apis-member';
  const picker = document.createElement('select');
  picker.setAttribute('aria-label', `Member for ${label}`);
  const available = active.filter(m => !holdsRole(m, role));
  picker.add(new Option(available.length ? 'Choose a member' : 'No eligible members', ''));
  for (const member of available) picker.add(new Option(personName(member), member.identity_id));
  picker.disabled = busy || !available.length;
  const add = document.createElement('button');
  add.type = 'button';
  add.className = 'quiet';
  add.textContent = 'Assign role';
  add.disabled = true;
  picker.onchange = () => { add.disabled = busy || !picker.value; };
  add.onclick = () => { if (picker.value) change('assign', picker.value); };
  row.append(picker, add);
  host.append(row);
}
