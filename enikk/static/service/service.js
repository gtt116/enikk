const serviceHeaders = { 'X-Enikk-WebUI': '1' };

async function serviceRequest(path = '', method = 'GET') {
  let response;
  let body;
  try {
    response = await fetch(`/api/service${path}`, { method, headers: serviceHeaders, cache: 'no-store' });
    body = await response.json();
  } catch {
    throw new Error('ENIKK_UNAVAILABLE');
  }
  if (!response.ok || !body.ok) throw new Error(body.error?.code || 'ENIKK_UNAVAILABLE');
  return body.result;
}

function serviceApp() {
  return {
    lang: currentLang,
    dark: document.documentElement.classList.contains('dark'),
    view: 'connect',
    status: null,
    calls: [],
    version: '',
    capabilities: {},
    statusLoaded: false,
    checkingStatus: false,
    failuresOnly: false,
    windows: [],
    windowsLoaded: false,
    windowsError: '',
    loadingWindows: false,
    search: '',
    selectedHwnd: null,
    frame: null,
    capturing: false,
    captureError: '',
    showBoxes: true,
    copyStatus: '',
    pollTimer: null,
    copyTimer: null,

    init() {
      document.documentElement.lang = this.lang;
      this.refreshStatus();
      fetch('/api/status').then(response => response.ok ? response.json() : {}).then(data => {
        this.capabilities = data;
      }).catch(() => {});
      this.pollTimer = setInterval(() => this.refreshStatus(), 2500);
    },

    destroy() {
      clearInterval(this.pollTimer);
      clearTimeout(this.copyTimer);
    },

    tr(key, ...args) {
      return translate(this.lang, key, ...args);
    },

    async refreshStatus() {
      if (this.checkingStatus) return;
      this.checkingStatus = true;
      try {
        this.status = await serviceRequest();
        this.calls = this.status.calls;
        this.version = this.status.version;
        if (!urlLang) {
          this.lang = resolveLang(this.status.language) || this.lang;
          document.documentElement.lang = this.lang;
        }
      } catch {
        this.status = null;
      } finally {
        this.statusLoaded = true;
        this.checkingStatus = false;
      }
    },

    toggleTheme() {
      this.dark = !this.dark;
      localStorage.setItem('enikk-dark', this.dark ? '1' : '0');
    },

    get offline() { return this.statusLoaded && !this.status; },

    get desktopAvailable() { return Boolean(this.status?.desktop_available); },

    desktopLabel() {
      if (!this.statusLoaded) return this.tr('service.loading');
      if (!this.status) return this.tr('service.offline');
      return this.tr(this.desktopAvailable ? 'service.desktop_ready' : 'service.desktop_unavailable');
    },

    capabilityState(name) {
      const available = this.capabilities[name]?.available;
      return available === undefined ? 'idle' : available ? 'ok' : 'error';
    },

    powershellCommand(args) {
      if (!this.status) return '';
      const quote = value => `'${value.replaceAll("'", "''")}'`;
      const parameters = [...this.status.args, ...args].map(arg => /^[\w-]+$/.test(arg) ? arg : quote(arg));
      return ['&', quote(this.status.command), ...parameters].join(' ');
    },

    get connectionMethods() {
      const enikk = this.status && {
        command: this.status.command, args: [...this.status.args, 'mcp'],
      };
      return [
        {
          name: 'CLI', text: this.powershellCommand(['windows', 'list']),
          hint: 'service.cli_hint', guide: 'service.cli_guide',
          url: 'https://github.com/gtt116/enikk#set-up-the-enikk-skill-for-an-external-agent',
        },
        {
          name: 'MCP', text: enikk ? JSON.stringify({ mcpServers: { enikk } }, null, 2) : '',
          hint: 'service.mcp_hint', guide: 'service.mcp_guide',
          url: 'https://github.com/gtt116/enikk#connect-a-local-mcp-host',
        },
      ];
    },

    get previewCommand() {
      return this.selectedWindow ? this.powershellCommand(['observe', '--hwnd', this.selectedHwnd]) : '';
    },

    async copy(text) {
      try {
        await navigator.clipboard.writeText(text);
        this.copyStatus = 'service.copied';
      } catch {
        this.copyStatus = 'service.copy_failed';
      }
      clearTimeout(this.copyTimer);
      this.copyTimer = setTimeout(() => { this.copyStatus = ''; }, 2500);
    },

    get visibleCalls() {
      return this.failuresOnly ? this.calls.filter(call => call.error_code) : this.calls;
    },

    emptyCallsLabel() {
      if (!this.statusLoaded) return this.tr('service.loading');
      return this.tr(this.failuresOnly ? 'service.no_failures' : 'service.no_calls');
    },

    actionLabel(command) {
      const key = `service.commands.${command}`;
      const label = this.tr(key);
      return label === key ? command : label;
    },

    resultLabel(code) {
      if (!code) return this.tr('service.success');
      return this.tr(code === 'ACTION_UNCERTAIN' ? 'service.uncertain' : 'service.failed');
    },

    errorLabel(code) {
      const key = `service.errors.${code}`;
      const label = this.tr(key);
      return label === key ? this.tr('service.request_failed', code) : label;
    },

    formatTime(timestamp) {
      return new Date(timestamp).toLocaleTimeString(this.lang, { hour12: false });
    },

    windowLabel(window) {
      return window.title || (window.hwnd ? `HWND ${window.hwnd}` : this.tr('service.desktop'));
    },

    openWindows() {
      this.view = 'windows';
      if (!this.windowsLoaded) this.loadWindows();
    },

    async loadWindows() {
      if (this.loadingWindows) return;
      this.loadingWindows = true;
      this.windowsError = '';
      try {
        const result = await serviceRequest('/windows');
        this.windows = result.windows;
        this.windowsLoaded = true;
        if (!this.selectedWindow) this.selectWindow(null);
      } catch (error) {
        this.windowsError = error.message;
      } finally {
        this.loadingWindows = false;
      }
    },

    get visibleWindows() {
      const query = this.search.trim().toLowerCase();
      return this.windows.filter(window => [window.title, window.exe, window.hwnd].some(value => value.toLowerCase().includes(query)));
    },

    get selectedWindow() { return this.windows.find(window => window.hwnd === this.selectedHwnd); },

    selectWindow(hwnd) {
      this.selectedHwnd = hwnd;
      this.frame = null;
      this.captureError = '';
    },

    async capture() {
      if (!this.selectedWindow || !this.desktopAvailable || this.capturing) return;
      const hwnd = this.selectedHwnd;
      this.capturing = true;
      this.captureError = '';
      this.frame = null;
      try {
        const frame = await serviceRequest(`/windows/${hwnd}/preview`, 'POST');
        if (this.selectedHwnd === hwnd) this.frame = frame;
      } catch (error) {
        if (this.selectedHwnd === hwnd) this.captureError = error.message;
      } finally {
        this.capturing = false;
      }
    },

    get textElements() { return this.frame?.ui_elements?.filter(element => element.text) || []; },

    boxStyle([left, top, right, bottom]) {
      return { left: `${left / 10}%`, top: `${top / 10}%`, width: `${(right - left) / 10}%`, height: `${(bottom - top) / 10}%` };
    },
  };
}
