// i18n module - translations and language utilities

const translations = {
  'zh-CN': {
    config: {
      title: '配置', model: '模型', default_model: '默认模型', provider: '提供商',
      base_url: 'API 地址', api_key: 'API 密钥', max_tokens: '最大令牌数', context_length: '上下文长度',
      context_length_auto: '自动', context_length_custom: '自定义',
      context_length_builtin_hint: '选择内置 provider 建议选择「自动」',
      testing: '测试中...', test_connection: '测试连接',
      connection_successful: '连接成功', connection_failed: '连接失败',
      im_platforms: '即时通讯平台', enabled: '启用', app_id: '应用 ID',
      client_secret: '客户端密钥', workspace: '工作区', screenshot_dir: '截图目录',
      browse_dir: '浏览目录', open_in_explorer: '在文件管理器中打开',
      weights_dir: '权重目录', max_screenshot_dim: '最大截图尺寸',
      logging: '日志', log_level: '日志级别', loading: '正在加载配置...',
      cancel: '取消', save: '保存', saving: '保存中...',
      saved_restart: '配置已保存，重启程序后生效',
      failed_load: '加载配置失败', failed_save: '保存配置失败',
      tab_basic: '基本配置', tab_apps: '应用配置', tab_advanced: '高级配置', tab_im: '即时通讯',
      basic_tip: '配置 AI 模型的 API 信息。支持 OpenAI 兼容的 API（如 OpenAI、Azure OpenAI、本地模型等）。',
      im_tip: '可选配置。如果你想通过即时通讯平台（如 QQ、钉钉）与 Agent 交互，可以在这里配置对应的平台信息。',
      show: '查看', hide: '隐藏', qq_open_platform: 'QQ开放平台',
      close_behavior: '关闭行为', close_behavior_ask: '每次询问',
      close_behavior_minimize: '最小化到托盘', close_behavior_close: '直接关闭',
      close_behavior_tip: '点击窗口关闭按钮时的行为。选择「最小化到托盘」后，程序会常驻系统托盘，可通过托盘图标重新打开窗口。',
      autostart: '开机自动启动', autostart_enabled: '启用',
      autostart_tip: '开启后 Enikk 将在系统启动时自动运行并最小化到托盘。需要管理员权限。',
      autostart_toggling: '设置中...',
    },
    sidebar: {
      new_chat: '新对话', collapse: '折叠侧边栏', dark_mode: '深色模式', light_mode: '浅色模式', no_conversations: '暂无对话', no_im_sessions: '暂无 IM 会话',
      im_status: '即时通讯连接状态', connected: '已连接', disconnected: '未连接',
      refresh: '刷新', open_home: '打开 Home 目录', open_logs: '打开日志目录', settings: '设置', exit: '退出', skills: '技能库', cron: '定时任务', cron_sessions: '定时会话', memory: '记忆',
      tab_chat: '对话', tab_cron: '定时', tab_im: 'IM',
      search_sessions: '搜索对话...',
      language: '语言', rename: '重命名', delete: '删除', rename_failed: '重命名失败',
      confirm_delete: '确定要删除对话「{title}」吗？',
      update_available: '有新版本 v{0}，点击查看',
      service_ready: 'API 就绪', service_off: 'API 未启用',
      service_ready_tip: 'Service 模式已就绪：enikk-cli 可以连接本机 Enikk',
      service_off_tip: 'Service 模式未启用：自动化接口不可用',
    },
    skills: {
      search: '搜索 Skills...', browser: 'Skills', empty: '暂无 Skills',
      select_hint: '从左侧选择一个 Skill 查看详情',
    },
    chat: {
      toggle_thinking: '切换思考过程', toggle_tool_calls: '切换工具调用',
      agent_mode: '内置 Agent', agent_mode_description: '在这里描述任务，让 Enikk 观察窗口并执行操作。',
      start_task: '开始任务', service_mode: '桌面服务',
      service_mode_description: '保持 Enikk 运行，让 Codex 或 Claude Code 通过 CLI 和 Skill 操作桌面。',
      connect_agent: '查看接入指南',
      load_more: '加载更多...', thinking: '思考中...', thought: '思考过程',
      call: '调用', step: '步骤', copy: '复制', message_placeholder: '输入消息...', args: '参数', result: '结果',
      stop: '停止', send: '发送', new_messages: '有新消息',
      mouse_cursor_tip: '图片中的红色十字表示鼠标当前位置'
    },
    stats: {
      details: '会话统计',
      context_usage: '上下文占用', context_na: '上下文',
      llm_time: 'LLM 时间', tool_time: '工具时间', ttft: '平均首 token 延迟', speed: '输出速度',
      cache_hit: '缓存命中', uncached_input: '未缓存输入', cached_input: '缓存输入', cache_write: '缓存写入',
      output: '输出', reasoning: '推理', api_calls: 'API 调用', tool_calls: '工具调用',
    },
    time: { today: '今天', yesterday: '昨天', last_7_days: '最近7天', older: '更早' },
    apps: {
      empty: '还没有配置应用', add: '添加应用', edit: '编辑应用',
      name: '名称', path: '路径', advanced: '高级设置',
      launcher_path: '启动器路径', timeout: '启动超时 (秒)',
      name_required: '请输入应用名称', path_required: '请选择可执行文件',
      save_failed: '保存失败', delete_failed: '删除失败',
      confirm_delete: '确定要删除应用 {name} 吗？',
      description_title: '应用配置说明',
      description_body: '在此注册应用后，AI Agent 可以通过名称快速启动它们。当你告诉 Agent "打开 XXX" 时，它会自动查找已注册的应用并执行完整的启动流程（包括启动器登录、等待加载等）。',
      description_tip: '你也可以直接告诉 Agent 添加应用，它会自动调用 register_app 工具完成注册。',
      advanced_warning: '以下配置项通常无需修改，仅在特殊情况下调整'
    },
    memory: {
      title: '学习配置',
      memory_enabled: '启用自动学习',
      memory_enabled_desc: 'Agent 会在后台自动总结经验',
      nudge_interval: '经验总结间隔',
      nudge_interval_desc: '每 N 次对话后触发经验总结',
      creation_nudge_interval: '技能总结间隔',
      creation_nudge_interval_desc: '每 N 次工具调用后触发技能总结',
      view_title: '记忆', memory_file: 'memory.md', user_file: 'user.md',
      empty: '暂无内容', edit: '编辑', save: '保存', saving: '保存中...', cancel: '取消',
      saved_hint: '已保存，启动新会话后生效',
    },
    status: {
      icon_finder: 'Icon Finder', ocr: 'OCR', im: 'IM', connected: '已连接', disconnected: '未连接', not_configured: '未配置', cron_disabled: '定时任务已禁用',
      provider: '提供商', model_name: '模型', no_model: '未配置模型', context_length: '上下文长度', context_auto: '自动',
    },
    cron: {
      title: '定时任务',
      new_job: '新建任务',
      prompt: '执行内容',
      schedule: '调度规则',
      schedule_placeholder: '如: every 30m, 0 9 * * *, 2h',
      name: '任务名称',
      deliver: '结果投递',
      deliver_im: 'IM 消息',
      deliver_local: '本地保存',
      repeat: '重复次数',
      repeat_placeholder: '留空=无限',
      max_run_time: '超时(秒)',
      max_run_time_placeholder: '默认600',
      status: '状态',
      scheduled: '已调度',
      paused: '已暂停',
      running: '运行中',
      error: '错误',
      completed: '已完成',
      last_run: '上次运行',
      next_run: '下次运行',
      actions: '操作',
      confirm_delete: '确认删除此定时任务？',
      no_jobs: '暂无定时任务',
      save: '保存',
      cancel: '取消',
      edit: '编辑',
      pause: '暂停',
      resume: '恢复',
      trigger_now: '立即执行',
      delete: '删除',
      history: '执行历史',
      session_count: '{count} 次执行',
      no_sessions: '暂无执行记录',
      view_session: '查看会话',
      view_all_sessions: '查看全部执行记录',
      view_sessions: '查看执行记录',
      filter_active: '正在筛选',
      clear_filter: '清除筛选',
      search_placeholder: '搜索任务名称或 ID...',
    },
    confirm: {
      cancel: '取消', delete: '删除'
    },
    picker: {
      launch: '选择窗口', change: '切换窗口', launching: '正在启动...', tools: '工具',
      success: '已绑定窗口: {title}', launch_failed: '启动窗口选择器失败',
      unpick_failed: '解绑窗口失败',
    }
  },
  'en': {
    config: {
      title: 'Configuration', model: 'Model', default_model: 'Default Model',
      provider: 'Provider', base_url: 'Base URL', api_key: 'API Key', max_tokens: 'Max Tokens', context_length: 'Context Length',
      context_length_auto: 'Auto', context_length_custom: 'Custom',
      context_length_builtin_hint: 'Recommended to use "Auto" for built-in providers',
      testing: 'Testing...', test_connection: 'Test Connection',
      connection_successful: 'Connection successful', connection_failed: 'Connection failed',
      im_platforms: 'IM Platforms', enabled: 'Enabled', app_id: 'App ID',
      client_secret: 'Client Secret', workspace: 'Workspace', screenshot_dir: 'Screenshot Directory',
      browse_dir: 'Browse directory', open_in_explorer: 'Open in file explorer',
      weights_dir: 'Weights Directory', max_screenshot_dim: 'Max Screenshot Dimension',
      logging: 'Logging', log_level: 'Log Level', loading: 'Loading configuration...',
      cancel: 'Cancel', save: 'Save', saving: 'Saving...',
      saved_restart: 'Configuration saved, restart to take effect',
      failed_load: 'Failed to load configuration', failed_save: 'Failed to save configuration',
      tab_basic: 'Basic', tab_apps: 'Apps', tab_advanced: 'Advanced', tab_im: 'IM',
      basic_tip: 'Configure your AI model API settings. Supports OpenAI-compatible APIs (OpenAI, Azure OpenAI, local models, etc.).',
      im_tip: 'Optional. If you want to interact with the Agent via IM platforms (like QQ, DingTalk), configure them here.',
      show: 'Show', hide: 'Hide', qq_open_platform: 'QQ Open Platform',
      close_behavior: 'Close Behavior', close_behavior_ask: 'Ask every time',
      close_behavior_minimize: 'Minimize to tray', close_behavior_close: 'Close app',
      close_behavior_tip: 'What happens when you click the close button. With "Minimize to tray", the app stays running in the system tray and can be reopened from there.',
      autostart: 'Auto-start on Boot', autostart_enabled: 'Enabled',
      autostart_tip: 'When enabled, Enikk will start automatically on system boot and minimize to the tray. Requires administrator privileges.',
      autostart_toggling: 'Applying...',
    },
    sidebar: {
      new_chat: 'New Chat', collapse: 'Collapse sidebar', dark_mode: 'Dark mode', light_mode: 'Light mode', no_conversations: 'No conversations yet', no_im_sessions: 'No IM sessions',
      im_status: 'IM Bridge connection status', connected: 'Connected', disconnected: 'Disconnected',
      refresh: 'Refresh', open_home: 'Open Home directory', open_logs: 'Open Logs directory', settings: 'Settings', exit: 'Exit', skills: 'Skills', cron: 'Cron Jobs', cron_sessions: 'Cron Sessions', memory: 'Memory',
      tab_chat: 'Chat', tab_cron: 'Cron', tab_im: 'IM',
      search_sessions: 'Search conversations...',
      language: 'Language', rename: 'Rename', delete: 'Delete', rename_failed: 'Rename failed',
      confirm_delete: 'Delete conversation "{title}"?',
      update_available: 'New version v{0} available, click to view',
      service_ready: 'API ready', service_off: 'API off',
      service_ready_tip: 'Service mode ready: enikk-cli can reach this Enikk instance',
      service_off_tip: 'Service mode disabled: the automation API is unavailable',
    },
    skills: {
      search: 'Search skills...', browser: 'Skills', empty: 'No skills found',
      select_hint: 'Select a skill from the sidebar to view details',
    },
    chat: {
      toggle_thinking: 'Toggle thinking', toggle_tool_calls: 'Toggle tool calls',
      agent_mode: 'Built-in agent', agent_mode_description: 'Describe a task here and Enikk will inspect the window and act on it.',
      start_task: 'Start a task', service_mode: 'Desktop service',
      service_mode_description: 'Keep Enikk running so Codex or Claude Code can use the CLI and Skill to operate your desktop.',
      connect_agent: 'Open setup guide',
      load_more: 'Load more...', thinking: 'Thinking...', thought: 'Thought',
      call: 'call', step: 'Step', copy: 'Copy', message_placeholder: 'Message Enikk', args: 'Args', result: 'Result',
      stop: 'Stop', send: 'Send', new_messages: 'New messages',
      mouse_cursor_tip: 'The red crosshair in the image indicates the current mouse position'
    },
    stats: {
      details: 'Session statistics',
      context_usage: 'Context usage', context_na: 'Context',
      llm_time: 'LLM time', tool_time: 'Tool time', ttft: 'Avg time to first token', speed: 'Tokens per second',
      cache_hit: 'Cache hit', uncached_input: 'Uncached input', cached_input: 'Cached input', cache_write: 'Cache write',
      output: 'Output', reasoning: 'Reasoning', api_calls: 'API calls', tool_calls: 'Tool calls',
    },
    time: { today: 'Today', yesterday: 'Yesterday', last_7_days: 'Last 7 days', older: 'Older' },
    apps: {
      empty: 'No apps configured yet', add: 'Add App', edit: 'Edit App',
      name: 'Name', path: 'Path', advanced: 'Advanced Settings',
      launcher_path: 'Launcher Path', timeout: 'Launch Timeout (seconds)',
      name_required: 'Please enter app name', path_required: 'Please select executable file',
      save_failed: 'Save failed', delete_failed: 'Delete failed',
      confirm_delete: 'Are you sure you want to delete app {name}?',
      description_title: 'About App Configuration',
      description_body: 'Register your apps here so the AI Agent can launch them by name. When you tell the Agent to "open XXX", it automatically finds the registered app and executes the full launch flow (including launcher login, loading screens, etc.).',
      description_tip: 'You can also ask the Agent to add apps directly — it will call the register_app tool automatically.',
      advanced_warning: 'These settings typically do not need to be modified. Only adjust if you know what you are doing.'
    },
    memory: {
      title: 'Learning',
      memory_enabled: 'Enable Auto Learning',
      memory_enabled_desc: 'Agent will summarize experiences in the background',
      nudge_interval: 'Experience Summary Interval',
      nudge_interval_desc: 'Trigger experience summary every N conversations',
      creation_nudge_interval: 'Skill Summary Interval',
      creation_nudge_interval_desc: 'Trigger skill summary every N tool calls',
      view_title: 'Memory', memory_file: 'memory.md', user_file: 'user.md',
      empty: 'No content', edit: 'Edit', save: 'Save', saving: 'Saving...', cancel: 'Cancel',
      saved_hint: 'Saved. Changes take effect in a new session.',
    },
    status: {
      icon_finder: 'Icon Finder', ocr: 'OCR', im: 'IM', connected: 'Connected', disconnected: 'Disconnected', not_configured: 'Not configured', cron_disabled: 'Cron disabled',
      provider: 'Provider', model_name: 'Model', no_model: 'No model configured', context_length: 'Context Length', context_auto: 'Auto',
    },
    cron: {
      title: 'Cron Jobs',
      new_job: 'New Job',
      prompt: 'Task',
      schedule: 'Schedule',
      schedule_placeholder: 'e.g. every 30m, 0 9 * * *, 2h',
      name: 'Name',
      deliver: 'Deliver to',
      deliver_im: 'IM Message',
      deliver_local: 'Local Only',
      repeat: 'Repeat',
      repeat_placeholder: 'Empty = forever',
      max_run_time: 'Timeout (sec)',
      max_run_time_placeholder: 'Default 600',
      status: 'Status',
      scheduled: 'Scheduled',
      paused: 'Paused',
      running: 'Running',
      error: 'Error',
      completed: 'Completed',
      last_run: 'Last Run',
      next_run: 'Next Run',
      actions: 'Actions',
      confirm_delete: 'Delete this cron job?',
      no_jobs: 'No cron jobs',
      save: 'Save',
      cancel: 'Cancel',
      edit: 'Edit',
      pause: 'Pause',
      resume: 'Resume',
      trigger_now: 'Trigger now',
      delete: 'Delete',
      history: 'History',
      session_count: '{count} runs',
      no_sessions: 'No execution history',
      view_session: 'View session',
      view_all_sessions: 'View all execution history',
      view_sessions: 'View execution history',
      filter_active: 'Filtering',
      clear_filter: 'Clear filter',
      search_placeholder: 'Search by job name or ID...',
    },
    confirm: {
      cancel: 'Cancel', delete: 'Delete'
    },
    picker: {
      launch: 'Pick Window', change: 'Change Window', launching: 'Launching...', tools: 'Tools',
      success: 'Bound to window: {title}', launch_failed: 'Failed to launch window picker',
      unpick_failed: 'Failed to unbind window',
    }
  }
};

function resolveLang(lang) {
  if (translations[lang]) return lang;
  const prefix = lang.split('-')[0];
  for (const key of Object.keys(translations)) {
    if (key.startsWith(prefix)) return key;
  }
  console.warn('[i18n] Unsupported language, falling back to default:', lang);
  return null;
}

let currentLang = 'zh-CN';

// Read language from URL parameter (passed by backend)
const urlLang = new URLSearchParams(window.location.search).get('lang');
if (urlLang) {
  const resolved = resolveLang(urlLang);
  if (resolved) {
    currentLang = resolved;
    console.log('[i18n] Loaded language from URL:', currentLang);
  }
}

function t(key, ...args) {
  const keys = key.split('.');
  let value = translations[currentLang];

  for (const k of keys) {
    if (value && typeof value === 'object') {
      value = value[k];
    } else {
      return key;
    }
  }

  if (value === undefined) return key;

  if (args.length > 0 && typeof value === 'string') {
    return value.replace(/\{(\d+)\}/g, (match, index) => {
      return args[parseInt(index)] !== undefined ? args[parseInt(index)] : match;
    });
  }

  return value;
}

function setLang(lang) {
  const resolved = resolveLang(lang);
  if (resolved) {
    currentLang = resolved;
    window.dispatchEvent(new CustomEvent('language-changed'));
  }
}
