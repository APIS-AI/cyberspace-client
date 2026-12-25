import { command, getAvailableSurnames, logoutAccount, postWallet } from '/v2/api.js';

function createRainController(canvas) {
  let rafId = 0;
  let running = false;
  let drops = [];
  const glyphs = '0123456789ABCDEF<>[]{}#$%&*+-=';
  const fontSize = 16;

  function resize() {
    if (!canvas) return;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    if (!width || !height) return;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = Math.floor(width * ratio);
    canvas.height = Math.floor(height * ratio);
    const context = canvas.getContext('2d');
    if (context) context.setTransform(ratio, 0, 0, ratio, 0, 0);
    const count = Math.max(1, Math.ceil(width / fontSize));
    drops = Array.from({ length: count }, () => Math.random() * (height / fontSize));
  }

  function frame() {
    if (!running || !canvas) return;
    const context = canvas.getContext('2d');
    if (!context) return;
    const width = canvas.clientWidth;
    const height = canvas.clientHeight;
    context.fillStyle = 'rgba(3, 6, 15, 0.22)';
    context.fillRect(0, 0, width, height);
    context.font = `${fontSize}px ui-monospace, monospace`;
    for (let i = 0; i < drops.length; i += 1) {
      const glyph = glyphs[Math.floor(Math.random() * glyphs.length)];
      context.fillStyle = Math.random() > 0.92 ? '#f4fff8' : 'rgba(120, 255, 176, 0.72)';
      context.fillText(glyph, i * fontSize, drops[i] * fontSize);
      if (drops[i] * fontSize > height && Math.random() > 0.975) drops[i] = 0;
      else drops[i] += 1;
    }
    rafId = window.requestAnimationFrame(frame);
  }

  window.addEventListener('resize', () => {
    if (running) resize();
  });

  return {
    start() {
      if (running || !canvas) return;
      if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
      running = true;
      resize();
      rafId = window.requestAnimationFrame(frame);
    },
    stop() {
      running = false;
      if (rafId) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    },
  };
}

function browserProvider() {
  if (window.solana && typeof window.solana.signMessage === 'function') return window.solana;
  if (window.solflare && typeof window.solflare.signMessage === 'function') return window.solflare;
  return null;
}

function signatureBytes(signed) {
  const raw = signed && signed.signature ? signed.signature : signed;
  if (raw instanceof Uint8Array) return raw;
  if (Array.isArray(raw)) return Uint8Array.from(raw);
  return null;
}

function bytesToBase64(bytes) {
  let binary = '';
  for (let i = 0; i < bytes.length; i += 1) binary += String.fromCharCode(bytes[i]);
  return btoa(binary);
}

async function signBrowserMessage(provider, message) {
  const signed = await provider.signMessage(new TextEncoder().encode(message), 'utf8');
  const bytes = signatureBytes(signed);
  if (!bytes) throw new Error('The wallet did not return a signature.');
  return bytesToBase64(bytes);
}

async function copyText(text, button, defaultLabel) {
  try {
    await navigator.clipboard.writeText(text);
    button.textContent = 'Copied!';
    window.setTimeout(() => {
      button.textContent = defaultLabel;
    }, 1800);
  } catch {
    button.textContent = 'Select & copy';
    window.setTimeout(() => {
      button.textContent = defaultLabel;
    }, 2000);
  }
}

function triggerJsonDownload(documentText, filename) {
  const blob = new Blob([documentText], { type: 'application/json' });
  const link = document.createElement('a');
  link.href = URL.createObjectURL(blob);
  link.download = filename || 'cyberspace-wallets.json';
  link.click();
  URL.revokeObjectURL(link.href);
}

export function createGate({ onEnterDesk, selectedWalletName }) {
  let savedName = '';
  const gateEl = document.getElementById('gate');
  const titleEl = document.getElementById('gate-title');
  const subtitleEl = document.getElementById('gate-subtitle');
  const errorEl = document.getElementById('gate-error');
  const successEl = document.getElementById('gate-success');

  const viewReturning = document.getElementById('view-returning');
  const viewAuth = document.getElementById('view-auth');
  const viewBackup = document.getElementById('view-backup');

  const rain = createRainController(document.getElementById('gate-rain'));

  let activeAuthTab = 'create';
  let activeSigninMethod = 'browser';
  let allSurnames = [];
  let surnamesLoaded = false;
  let pendingCreatePassword = '';
  let pendingBackupData = null;

  function clearMessages() {
    errorEl.textContent = '';
    errorEl.classList.add('hidden');
    successEl.textContent = '';
    successEl.classList.add('hidden');
  }

  function showError(message) {
    successEl.classList.add('hidden');
    errorEl.textContent = String(message || 'Something went wrong.');
    errorEl.classList.remove('hidden');
  }

  function showSuccess(message) {
    errorEl.classList.add('hidden');
    successEl.textContent = String(message || '');
    successEl.classList.remove('hidden');
  }

  function setBusy(button, busy, busyLabel, idleLabel) {
    if (!button) return;
    button.disabled = busy;
    button.textContent = busy ? busyLabel : idleLabel;
  }

  function wipeBackupMemory() {
    pendingCreatePassword = '';
    pendingBackupData = null;
    document.getElementById('backup-phrase').textContent = '';
    document.getElementById('backup-wallets-list').replaceChildren();
    document.getElementById('backup-confirm-check').checked = false;
    document.getElementById('backup-enter-btn').disabled = true;
  }

  function showOnly(view) {
    viewReturning.classList.toggle('hidden', view !== 'returning');
    viewAuth.classList.toggle('hidden', view !== 'auth');
    viewBackup.classList.toggle('hidden', view !== 'backup');
  }

  function showReturning(account, localStatus = null, saved = '') {
    savedName = saved;
    wipeBackupMemory();
    clearMessages();
    const isWalletAccount = Boolean(account && account.logged_in && account.key_on_client);
    let name = String(savedName || account?.canonical_name || '').trim();
    if (!name && localStatus) {
      const cfg = String(localStatus.config_path || '');
      const match = cfg.match(/([^/]+)\/[^/]+\.toml$/);
      name = String(localStatus.display_name || (match ? match[1].replace(/_/g, ' ') : 'This machine')).trim();
    }
    if (!name) name = 'Resident';
    document.getElementById('returning-name').textContent = name;
    document.getElementById('returning-avatar').textContent = (name[0] || 'C').toUpperCase();
    const metaSub = document.querySelector('#view-returning .identity-meta .muted');
    if (metaSub) {
      metaSub.textContent = isWalletAccount
        ? 'Keys stored on this device'
        : 'Configured local profile on this machine';
    }
    document.getElementById('toggle-backup-drawer').classList.toggle('hidden', !isWalletAccount);
    document.getElementById('backup-drawer').classList.add('hidden');
    titleEl.textContent = 'Welcome back';
    subtitleEl.textContent = savedName ? 'Sign in with the wallet saved on this device.' : isWalletAccount
      ? 'Unlock your local keys to step into Cyberspace.'
      : 'Connect with this machine’s configured identity.';
    showOnly('returning');
  }

  function showAuth(tab = 'create') {
    wipeBackupMemory();
    clearMessages();
    showOnly('auth');
    setAuthTab(tab);
  }

  function showBackup(created, password) {
    clearMessages();
    pendingCreatePassword = password;
    pendingBackupData = created;
    titleEl.textContent = 'Save your recovery phrase';
    subtitleEl.textContent = 'One quick step before you enter Cyberspace.';

    const phrase = (created.identity && created.identity.recovery_phrase) || created.recovery_phrase || '';
    document.getElementById('backup-phrase').textContent = phrase || '(No recovery phrase returned)';

    const list = document.getElementById('backup-wallets-list');
    list.replaceChildren();
    for (const [label, wallet] of [['Identity', created.identity], ['Pay', created.pay], ['Public', created.public]]) {
      if (!wallet || !wallet.address) continue;
      const item = document.createElement('div');
      item.className = 'wallet-item';
      const head = document.createElement('div');
      head.className = 'wallet-item-head';
      const strong = document.createElement('strong');
      strong.textContent = `${label} wallet`;
      head.append(strong);
      if (wallet.secret) {
        const copyBtn = document.createElement('button');
        copyBtn.type = 'button';
        copyBtn.className = 'btn small ghost';
        copyBtn.textContent = 'Copy key';
        copyBtn.addEventListener('click', () => copyText(wallet.secret, copyBtn, 'Copy key'));
        head.append(copyBtn);
      }
      const addr = document.createElement('p');
      addr.className = 'mono-sub';
      addr.textContent = `Address: ${wallet.address}`;
      item.append(head, addr);
      if (wallet.secret) {
        const sec = document.createElement('p');
        sec.className = 'mono-secret small';
        sec.textContent = wallet.secret;
        item.append(sec);
      }
      list.append(item);
    }

    document.getElementById('backup-confirm-check').checked = false;
    document.getElementById('backup-enter-btn').disabled = true;
    showOnly('backup');
  }

  function takeClaimToken(mode) {
    const field = document.getElementById(mode + '-claim-token');
    const token = field.value.trim();
    field.value = '';
    return token ? { claim_token: token } : {};
  }

  function setAuthTab(tab) {
    document.getElementById('create-claim-token').value = '';
    document.getElementById('import-claim-token').value = '';
    activeAuthTab = tab;
    clearMessages();
    const isCreate = tab === 'create';
    document.getElementById('tab-create').setAttribute('aria-selected', String(isCreate));
    document.getElementById('tab-signin').setAttribute('aria-selected', String(!isCreate));
    document.getElementById('panel-create').classList.toggle('hidden', !isCreate);
    document.getElementById('panel-signin').classList.toggle('hidden', isCreate);
    titleEl.textContent = isCreate ? 'Create your identity' : 'Sign in';
    subtitleEl.textContent = isCreate
      ? 'Pick a name and set a password to protect your local keys.'
      : 'Choose how you want to restore or connect your identity.';
    if (isCreate) ensureSurnamesLoaded();
    else updateBrowserWalletNotice();
  }

  function setSigninMethod(method) {
    if (method !== 'import') document.getElementById('import-claim-token').value = '';
    activeSigninMethod = method;
    clearMessages();
    document.querySelectorAll('[data-signin-method]').forEach((btn) => {
      const on = btn.dataset.signinMethod === method;
      btn.classList.toggle('active', on);
      btn.setAttribute('aria-pressed', String(on));
    });
    document.getElementById('signin-browser-form').classList.toggle('hidden', method !== 'browser');
    document.getElementById('signin-import-form').classList.toggle('hidden', method !== 'import');
    document.getElementById('signin-secret-form').classList.toggle('hidden', method !== 'secret');
    if (method === 'browser') updateBrowserWalletNotice();
  }

  function updateBrowserWalletNotice() {
    const missing = document.getElementById('browser-wallet-missing');
    if (missing) missing.classList.toggle('hidden', Boolean(browserProvider()));
  }

  function renderSurnameList(query = '') {
    const container = document.getElementById('surname-list');
    const hidden = document.getElementById('create-surname');
    const hint = document.getElementById('surname-selected-hint');
    const q = String(query || '').trim().toLowerCase();
    const matches = q ? allSurnames.filter((name) => name.toLowerCase().includes(q)) : allSurnames;
    container.replaceChildren();
    if (!matches.length) {
      const empty = document.createElement('p');
      empty.className = 'surname-empty';
      if (!surnamesLoaded) empty.textContent = 'Loading available last names…';
      else if (q) empty.textContent = 'No matching last names.';
      else empty.textContent = 'No last names are available right now.';
      container.append(empty);
      return;
    }
    const chosen = hidden.value;
    for (const name of matches) {
      const opt = document.createElement('button');
      opt.type = 'button';
      opt.className = chosen === name ? 'surname-opt selected' : 'surname-opt';
      opt.setAttribute('role', 'option');
      opt.setAttribute('aria-selected', String(chosen === name));
      opt.textContent = name;
      opt.addEventListener('click', () => {
        hidden.value = name;
        hint.textContent = `Selected: ${name}`;
        hint.classList.add('valid');
        renderSurnameList(document.getElementById('surname-filter').value);
      });
      container.append(opt);
    }
  }

  async function loadAvailableSurnames() {
    const data = await getAvailableSurnames();
    const items = Array.isArray(data.items) ? data.items : [];
    allSurnames = items
      .map((item) => String((item && item.surname_display) || '').trim())
      .filter((name) => /^[A-Za-z]+$/.test(name));
    surnamesLoaded = true;
    const hidden = document.getElementById('create-surname');
    const hint = document.getElementById('surname-selected-hint');
    if (hidden.value && !allSurnames.includes(hidden.value)) {
      hidden.value = '';
      hint.textContent = 'Select a last name from the list above.';
      hint.classList.remove('valid');
    }
    renderSurnameList(document.getElementById('surname-filter').value);
  }

  function ensureSurnamesLoaded() {
    loadAvailableSurnames().catch((err) => {
      surnamesLoaded = false;
      allSurnames = [];
      renderSurnameList('');
      showError(err.message || 'Could not load available last names.');
    });
  }

  async function connectAndEnter({ passphrase = '', nodeEndpoint = '' } = {}) {
    const payload = {};
    if (nodeEndpoint.trim()) payload.node_endpoint = nodeEndpoint.trim();
    if (passphrase) payload.passphrase = passphrase;
    const status = await command('connect', payload);
    wipeBackupMemory();
    hide();
    await onEnterDesk(status);
  }

  function bindPasswordToggles() {
    document.querySelectorAll('[data-toggle-password]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const input = document.getElementById(btn.dataset.togglePassword);
        if (!input) return;
        const showing = input.type === 'text';
        input.type = showing ? 'password' : 'text';
        btn.textContent = showing ? 'Show' : 'Hide';
        btn.setAttribute('aria-label', showing ? 'Show password' : 'Hide password');
      });
    });
  }

  function bindEvents() {
    bindPasswordToggles();

    document.getElementById('tab-create').addEventListener('click', () => setAuthTab('create'));
    document.getElementById('tab-signin').addEventListener('click', () => setAuthTab('signin'));
    document.querySelectorAll('[data-signin-method]').forEach((btn) => {
      btn.addEventListener('click', () => setSigninMethod(btn.dataset.signinMethod));
    });

    document.getElementById('surname-filter').addEventListener('input', (event) => {
      renderSurnameList(event.target.value);
    });

    const pwInput = document.getElementById('create-password');
    const confirmInput = document.getElementById('create-password-confirm');
    const confirmHint = document.getElementById('create-confirm-hint');
    const syncPasswordHints = () => {
      const pw = pwInput.value;
      const cf = confirmInput.value;
      if (!cf) {
        confirmHint.textContent = '';
        confirmHint.classList.remove('valid', 'invalid');
        return;
      }
      if (pw === cf && pw.trim().length >= 8) {
        confirmHint.textContent = 'Passwords match.';
        confirmHint.classList.add('valid');
        confirmHint.classList.remove('invalid');
      } else {
        confirmHint.textContent = pw !== cf ? 'Passwords do not match yet.' : 'Use at least 8 characters.';
        confirmHint.classList.add('invalid');
        confirmHint.classList.remove('valid');
      }
    };
    pwInput.addEventListener('input', syncPasswordHints);
    confirmInput.addEventListener('input', syncPasswordHints);

    // Returning user submit
    document.getElementById('returning-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      clearMessages();
      const btn = document.getElementById('returning-enter-btn');
      setBusy(btn, true, 'Connecting…', 'Enter Cyberspace');
      try {
        const passphrase = document.getElementById('returning-password').value;
        const nodeEndpoint = document.getElementById('returning-node').value;
        if (savedName) {
          const [first_name, surname] = savedName.split(' ');
          const payload = { first_name, surname };
          if (passphrase) payload.key_password = passphrase;
          await postWallet('/account/wallet/saved/login', payload);
          savedName = '';
        }
        await connectAndEnter({ passphrase, nodeEndpoint });
        document.getElementById('returning-password').value = '';
      } catch (err) {
        showError(err.message || 'Could not connect to Cyberspace.');
      } finally {
        setBusy(btn, false, 'Connecting…', 'Enter Cyberspace');
      }
    });

    // Returning user backup drawer & switch account
    document.getElementById('toggle-backup-drawer').addEventListener('click', () => {
      document.getElementById('backup-drawer').classList.toggle('hidden');
    });

    document.getElementById('drawer-export-btn').addEventListener('click', async () => {
      clearMessages();
      const password = document.getElementById('drawer-password').value;
      if (password.trim().length < 8) {
        showError('Enter a backup password of at least 8 characters.');
        return;
      }
      const btn = document.getElementById('drawer-export-btn');
      setBusy(btn, true, 'Exporting…', 'Download backup (.json)');
      try {
        const exported = await postWallet('/account/wallet/export', { password });
        triggerJsonDownload(exported.document, exported.filename);
        document.getElementById('drawer-password').value = '';
        showSuccess('Encrypted wallet backup downloaded.');
      } catch (err) {
        showError(err.message || 'Could not export wallets.');
      } finally {
        setBusy(btn, false, 'Exporting…', 'Download backup (.json)');
      }
    });

    document.getElementById('drawer-protect-btn').addEventListener('click', async () => {
      clearMessages();
      const password = document.getElementById('drawer-password').value;
      if (password.trim().length < 8) {
        showError('Enter a password of at least 8 characters to encrypt local keys.');
        return;
      }
      const btn = document.getElementById('drawer-protect-btn');
      setBusy(btn, true, 'Encrypting…', 'Encrypt local keys');
      try {
        const result = await postWallet('/account/wallet/protect', { password });
        document.getElementById('drawer-password').value = '';
        showBackup(result, password);
        showSuccess('Local keys are now encrypted. Save your recovery phrase below.');
      } catch (err) {
        showError(err.message || 'Could not encrypt stored keys.');
      } finally {
        setBusy(btn, false, 'Encrypting…', 'Encrypt local keys');
      }
    });

    document.getElementById('switch-account-btn').addEventListener('click', async () => {
      clearMessages();
      try {
        await logoutAccount();
      } catch {
        // Proceed to auth view even if cookie already cleared
      }
      showAuth('signin');
    });

    // Create account submit
    document.getElementById('panel-create').addEventListener('submit', async (event) => {
      event.preventDefault();
      clearMessages();
      const firstName = document.getElementById('create-first').value.trim();
      const surname = document.getElementById('create-surname').value.trim();
      const password = document.getElementById('create-password').value;
      const confirm = document.getElementById('create-password-confirm').value;

      if (!/^[A-Za-z]+$/.test(firstName)) {
        showError('First name should use letters only.');
        return;
      }
      if (!/^[A-Za-z]+$/.test(surname)) {
        showError('Please choose a last name from the list.');
        return;
      }
      try {
        await loadAvailableSurnames();
      } catch (err) {
        showError(err.message || 'Could not load available last names.');
        return;
      }
      if (!allSurnames.includes(surname)) {
        showError('That last name is not available.');
        return;
      }
      if (password.trim().length < 8) {
        showError('Use a key password of at least 8 characters.');
        return;
      }
      if (password !== confirm) {
        showError('The key passwords do not match.');
        return;
      }

      const btn = document.getElementById('create-submit-btn');
      setBusy(btn, true, 'Creating wallets…', 'Create account');
      try {
        const created = await postWallet('/account/wallet/create', {
          first_name: firstName,
          surname,
          key_password: password,
          ...takeClaimToken('create'),
        });
        document.getElementById('create-password').value = '';
        document.getElementById('create-password-confirm').value = '';
        showBackup(created, password);
      } catch (err) {
        showError(err.message || 'Could not create your account.');
      } finally {
        setBusy(btn, false, 'Creating wallets…', 'Create account');
      }
    });

    // Browser wallet sign-in
    document.getElementById('signin-browser-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      clearMessages();
      const provider = browserProvider();
      if (!provider) {
        updateBrowserWalletNotice();
        showError('No browser wallet is installed. Install Phantom or Solflare, or use another sign-in method.');
        return;
      }
      const names = {
        first_name: document.getElementById('browser-first').value.trim(),
        surname: document.getElementById('browser-surname').value.trim(),
      };
      const btn = document.getElementById('browser-submit-btn');
      setBusy(btn, true, 'Waiting for wallet…', 'Connect browser wallet');
      try {
        const connected = await provider.connect();
        const key = (connected && connected.publicKey) || provider.publicKey;
        const address = key.toBase58();
        const started = await postWallet('/account/wallet/browser/start', { ...names, public_key: address });
        const signature = await signBrowserMessage(provider, started.message || started.challenge);
        let finished = await postWallet('/account/wallet/browser/finish', {
          ...names,
          public_key: address,
          signature,
          bind_id: started.bind_id || '',
          login_id: started.login_id || '',
        });
        if (finished.phase === 'sign') {
          const second = await signBrowserMessage(provider, finished.challenge);
          finished = await postWallet('/account/wallet/browser/finish', {
            ...names,
            public_key: address,
            signature: second,
            bind_id: '',
            login_id: finished.login_id || '',
          });
        }
        if (!finished.status || !finished.status.connected) {
          throw new Error('The sign-in finished without a session. Please try again.');
        }
        hide();
        await onEnterDesk(finished.status);
      } catch (err) {
        showError(err.message || 'Browser wallet sign-in failed.');
      } finally {
        setBusy(btn, false, 'Waiting for wallet…', 'Connect browser wallet');
      }
    });

    // Import encrypted backup
    document.getElementById('signin-import-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      clearMessages();
      const file = document.getElementById('import-file').files[0];
      if (!file) {
        showError('Choose an encrypted wallet backup file (.json).');
        return;
      }
      if (file.size > 20000) {
        showError('That file is too large to be a Cyberspace wallet backup.');
        return;
      }
      const password = document.getElementById('import-password').value;
      const btn = document.getElementById('import-submit-btn');
      setBusy(btn, true, 'Importing…', 'Import & Enter Cyberspace');
      try {
        const documentText = await file.text();
        const imported = await postWallet('/account/wallet/import', { password, document: documentText, ...takeClaimToken('import') });
        document.getElementById('import-password').value = '';
        try {
          await connectAndEnter({ passphrase: password });
        } catch (connectErr) {
          showReturning({ logged_in: true, key_on_client: true, canonical_name: imported.canonical_name });
          showError(connectErr.message || 'Imported! Enter your key password to connect.');
        }
      } catch (err) {
        showError(err.message || 'Could not import that wallet file.');
      } finally {
        setBusy(btn, false, 'Importing…', 'Import & Enter Cyberspace');
      }
    });

    // Restore from recovery phrase or secret
    document.getElementById('signin-secret-form').addEventListener('submit', async (event) => {
      event.preventDefault();
      clearMessages();
      const firstName = document.getElementById('secret-first').value.trim();
      const surname = document.getElementById('secret-surname').value.trim();
      const secret = document.getElementById('secret-input').value.trim();
      const keyPassword = document.getElementById('secret-password').value;
      if (keyPassword && keyPassword.trim().length < 8) {
        showError('Use a key password of at least 8 characters, or leave it blank.');
        return;
      }
      const btn = document.getElementById('secret-submit-btn');
      setBusy(btn, true, 'Restoring…', 'Restore & Enter Cyberspace');
      try {
        const body = { first_name: firstName, surname, secret };
        if (keyPassword) body.key_password = keyPassword;
        const opened = await postWallet('/account/wallet/login', body);
        document.getElementById('secret-input').value = '';
        document.getElementById('secret-password').value = '';
        try {
          await connectAndEnter({ passphrase: keyPassword });
        } catch (connectErr) {
          showReturning({ logged_in: true, key_on_client: true, canonical_name: opened.canonical_name });
          showError(connectErr.message || 'Keys restored! Click Enter Cyberspace to connect.');
        }
      } catch (err) {
        showError(err.message || 'Could not restore identity from that secret.');
      } finally {
        setBusy(btn, false, 'Restoring…', 'Restore & Enter Cyberspace');
      }
    });

    // Backup step actions
    document.getElementById('copy-phrase-btn').addEventListener('click', (event) => {
      const text = document.getElementById('backup-phrase').textContent.trim();
      if (text) copyText(text, event.currentTarget, 'Copy phrase');
    });

    document.getElementById('backup-download-btn').addEventListener('click', async () => {
      clearMessages();
      if (!pendingCreatePassword) {
        showError('Set a password first to download an encrypted backup.');
        return;
      }
      const btn = document.getElementById('backup-download-btn');
      setBusy(btn, true, 'Preparing backup…', 'Download encrypted backup');
      try {
        const exported = await postWallet('/account/wallet/export', { password: pendingCreatePassword });
        triggerJsonDownload(exported.document, exported.filename);
        showSuccess('Encrypted backup downloaded.');
      } catch (err) {
        showError(err.message || 'Could not download encrypted backup.');
      } finally {
        setBusy(btn, false, 'Preparing backup…', 'Download encrypted backup');
      }
    });

    document.getElementById('backup-confirm-check').addEventListener('change', (event) => {
      document.getElementById('backup-enter-btn').disabled = !event.target.checked;
    });

    document.getElementById('backup-enter-btn').addEventListener('click', async () => {
      clearMessages();
      const btn = document.getElementById('backup-enter-btn');
      setBusy(btn, true, 'Entering Cyberspace…', 'Enter Cyberspace');
      try {
        await connectAndEnter({ passphrase: pendingCreatePassword });
      } catch (err) {
        const name = pendingBackupData && pendingBackupData.canonical_name;
        showReturning({ logged_in: true, key_on_client: true, canonical_name: name });
        showError(err.message || 'Account created! Enter your key password to connect.');
      } finally {
        setBusy(btn, false, 'Entering Cyberspace…', 'Enter Cyberspace');
      }
    });
  }

  async function show(account, message = '', localStatus = null) {
    const hasWalletSession = Boolean(account && account.logged_in && account.key_on_client);
    const hasLocalProfile = Boolean(localStatus && localStatus.ok && localStatus.config_path);
    const saved = selectedWalletName && hasLocalProfile && !account?.logged_in
      ? await selectedWalletName().catch(() => '') : '';
    gateEl.classList.remove('hidden');
    rain.start();
    if (!hasWalletSession && window.location.hash === '#create-account') {
      history.replaceState(null, '', location.pathname + location.search);
      showAuth('create');
    } else if (hasWalletSession || hasLocalProfile) {
      showReturning(account, localStatus, saved);
    } else {
      showAuth('create');
    }
    if (message) showError(message);
  }

  function hide() {
    rain.stop();
    gateEl.classList.add('hidden');
  }

  bindEvents();
  return { show, hide, showError };
}
