// Reuse the complete account gate. Only the Studio entry module starts the desk.
try {
  const response = await fetch('/v2/', { credentials: 'same-origin' });
  if (!response.ok) throw new Error('Account screen unavailable');
  const shell = new DOMParser().parseFromString(await response.text(), 'text/html');
  const gate = shell.getElementById('gate');
  const desk = shell.getElementById('desk');
  if (!gate || !desk) throw new Error('Incomplete client shell');
  document.body.replaceChildren(gate, desk);
  const { registerResidentPanels } = await import('./resident.js');
  registerResidentPanels();
  await import('./main.js');
} catch (error) {
  const message = document.createElement('p');
  message.setAttribute('role', 'alert');
  message.textContent = 'Could not open Cyberspace. ' + error.message;
  document.body.replaceChildren(message);
}
