const { createApp, ref, reactive, onMounted, computed, watch } = Vue;
const { ElMessage, ElMessageBox } = ElementPlus;

const app = createApp({
  delimiters: ['[[', ']]'],
  setup() {
    // Form state for creating a new task
    const form = reactive({
      title: '',
      global: { per_category_pages: 5, per_article_comments: 100, comments_max_workers: 8, comments_rpm: 120 },
      headers: {
        'Cookie': '',
        'Referer': 'https://weibo.com/',
        'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
        'X-Requested-With': 'XMLHttpRequest',
        'X-XSRF-TOKEN': '',
      }
    });

    // Task list state
    const tasks = ref([]);
    const pagination = reactive({ page: 1, limit: 10, total: 0 });
    const filters = reactive({ status: '', initiator: '', title: '', created_at_start: '', created_at_end: '', created_at_range: null });
    const loading = reactive({ defaults: false, creating: false, tasks: false });
    const dialogs = reactive({
      logs: {
        visible: false,
        loading: false,
        data: [],
        taskId: null,
        level: '',
        ts_range: null,
        ts_start: '',
        ts_end: '',
        q: '',
        pagination: { page: 1, limit: 50, total: 0 }
      },
      progress: {
        visible: false,
        taskId: null,
        data: { done_articles: 0, target_articles: 0, done_comments: 0, target_comments: 0 }
      },
      config: {
        visible: false,
        loading: false,
        saving: false,
        taskId: null,
        status: '',
        paused: false,
        allowHeadersEdit: false,
        allowRuntimeEdit: false,
        activeTab: 'headers',
        data: { headers: {}, global: {} },
        form: { headers: {}, global: {} },
        raw: ''
      }
    });

    // timers
    let refreshTimer = null;
    let logsTimer = null;
    let taskStream = null;
    let streamTaskId = null;

    // Computed: whether any task is actively running (in-memory)
    const isTaskRunning = computed(() => tasks.value.some(t => t.status === 'running' && t.active));

    const statusText = (s) => ({ pending: '未开始', running: '已开始', completed: '已完成', failed: '失败', cancelled: '已取消' }[s] || s);
    const statusTag = (s) => ({ pending: 'info', running: 'warning', completed: 'success', failed: 'danger', cancelled: '' }[s] || 'primary');

    const loadDefaults = async () => {
      loading.defaults = true;
      try {
        const res = await fetch('/spider/api/defaults');
        const data = await res.json();
        if (!data.success) throw new Error(data.message || '加载默认配置失败');
        if (data.headers) {
            // Only update headers that are present in the default response
            for(const key in form.headers){
                if(data.headers[key]){
                    form.headers[key] = data.headers[key];
                }
            }
        }
        if (data.global) Object.assign(form.global, data.global);
        ElMessage.success('默认配置已加载');
      } catch (e) { ElMessage.error(e.message); }
      finally { loading.defaults = false; }
    };

    const createTask = async () => {
      const payload = {
        title: form.title,
        headers: form.headers,
        global: form.global,
        items: [], // This is reserved for future use
      };
      loading.creating = true;
      try {
        const res = await fetch('/spider/api/tasks', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '创建失败');
        ElMessage.success('任务创建成功');
        await fetchTasks();
      } catch (e) { ElMessage.error(e.message); }
      finally { loading.creating = false; }
    };

    const fetchTasks = async () => {
      loading.tasks = true;
      try {
        // transform date range to start/end
        const params = { page: pagination.page, limit: pagination.limit, status: filters.status, initiator: filters.initiator, title: filters.title };
        if (filters.created_at_range && filters.created_at_range.length === 2) {
          params.created_at_start = filters.created_at_range[0];
          params.created_at_end = filters.created_at_range[1];
        }
        const p = new URLSearchParams(Object.fromEntries(Object.entries(params).filter(([_, v]) => v != null && v !== '')));
        const res = await fetch(`/spider/api/tasks?${p.toString()}`);
        const data = await res.json();
        if (!data.success) throw new Error(data.message || '加载失败');
        tasks.value = data.items || [];
        pagination.total = data.pagination?.total || 0;
        // ensure SSE stream for the active task (single-task policy)
        const active = tasks.value.find(t => t.status === 'running' && t.active);
        if (active) {
          ensureTaskStream(active.id);
        } else {
          closeTaskStream();
          // fallback to polling only if no SSE
          if (!refreshTimer) refreshTimer = setInterval(fetchTasks, 3000);
        }
      } catch (e) { ElMessage.error(e.message); }
      finally { loading.tasks = false; }
    };

    const ensureTaskStream = (taskId) => {
      if (taskStream && streamTaskId === taskId) return;
      closeTaskStream();
      if (refreshTimer) { clearInterval(refreshTimer); refreshTimer = null; }
      streamTaskId = taskId;
      try {
        taskStream = new EventSource(`/spider/api/tasks/${taskId}/stream`);
        taskStream.addEventListener('progress', (ev) => {
          try {
            const data = JSON.parse(ev.data);
            const row = tasks.value.find(t => t.id === taskId);
            if (row) {
              if (typeof data.done_articles === 'number') row.done_articles = data.done_articles;
              if (typeof data.done_comments === 'number') row.done_comments = data.done_comments;
              if (typeof data.target_articles === 'number') row.target_articles = data.target_articles;
              if (typeof data.target_comments === 'number') row.target_comments = data.target_comments;
            }
            if (dialogs.progress.visible && dialogs.progress.taskId === taskId) {
              dialogs.progress.data = {
                done_articles: data.done_articles ?? dialogs.progress.data.done_articles,
                target_articles: data.target_articles ?? dialogs.progress.data.target_articles,
                done_comments: data.done_comments ?? dialogs.progress.data.done_comments,
                target_comments: data.target_comments ?? dialogs.progress.data.target_comments,
              };
            }
          } catch {}
        });
        taskStream.addEventListener('log', (ev) => {
          try {
            const data = JSON.parse(ev.data);
            if (dialogs.logs.visible && dialogs.logs.taskId === taskId) {
              // Prepend new log to current page
              dialogs.logs.data.unshift({ id: Date.now(), item_id: data.item_id || null, level: data.level, message: data.message, ts: data.ts });
              if (dialogs.logs.data.length > dialogs.logs.pagination.limit) {
                dialogs.logs.data.pop();
              }
              dialogs.logs.pagination.total += 1;
            }
          } catch {}
        });
        taskStream.addEventListener('status', (ev) => {
          try {
            const data = JSON.parse(ev.data);
            if (data.status && data.status !== 'running') {
              // task finished or cancelled; refresh once and close stream
              fetchTasks();
              closeTaskStream();
            }
          } catch {}
        });
        taskStream.addEventListener('control', (ev) => {
          try {
            const data = JSON.parse(ev.data);
            const row = tasks.value.find(t => t.id === taskId);
            if (row && Object.prototype.hasOwnProperty.call(data, 'paused')) {
              row.paused = !!data.paused;
            }
          } catch {}
        });
        taskStream.onerror = () => {
          // fallback to polling
          closeTaskStream();
          if (!refreshTimer) refreshTimer = setInterval(fetchTasks, 3000);
        };
      } catch (e) {
        // no EventSource support; fallback to polling
        if (!refreshTimer) refreshTimer = setInterval(fetchTasks, 3000);
      }
    };

    const closeTaskStream = () => {
      if (taskStream) {
        try { taskStream.close(); } catch {}
      }
      taskStream = null; streamTaskId = null;
    };

    function hasHeaders(h) {
      if (!h) return false;
      const required = ['Cookie', 'Referer', 'User-Agent', 'X-Requested-With', 'X-XSRF-TOKEN'];
      return required.every(k => (h[k] || '').toString().trim() !== '');
    }

    const startTask = async (row) => {
      try {
        // Fetch config to validate before start
        const cfgRes = await fetch(`/spider/api/tasks/${row.id}/config`);
        const cfgData = await cfgRes.json();
        if (!cfgRes.ok || !cfgData.success) throw new Error(cfgData.message || '读取配置失败');
        const headersOk = hasHeaders(cfgData.headers);
        if (!headersOk) {
          ElMessage.error('Headers 配置不完整，请在“配置”中补充后再开始');
          return;
        }
        const res = await fetch(`/spider/api/tasks/${row.id}/start`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '启动失败');
        ElMessage.success('任务已开始');
        await fetchTasks();
      } catch (e) { ElMessage.error(e.message); }
    };

    const pauseTask = async (row) => {
      try {
        const res = await fetch(`/spider/api/tasks/${row.id}/pause`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '暂停失败');
        ElMessage.success('任务已暂停');
        await fetchTasks();
      } catch (e) { ElMessage.error(e.message); }
    };

    const resumeTask = async (row) => {
      try {
        const res = await fetch(`/spider/api/tasks/${row.id}/resume`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '恢复失败');
        ElMessage.success('任务已恢复');
        await fetchTasks();
      } catch (e) { ElMessage.error(e.message); }
    };

    const importTask = async (row) => {
      try {
        const res = await fetch(`/spider/api/tasks/${row.id}/import`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '导入失败');
        ElMessage.success('导入成功');
        await fetchTasks();
      } catch (e) { ElMessage.error(e.message); }
    };

    const cancelTask = async (row) => {
      try {
        await ElMessageBox.confirm('确定要终止这个正在运行的任务吗?', '终止任务', {
          confirmButtonText: '确定终止',
          cancelButtonText: '取消',
          type: 'warning',
        });
        const res = await fetch(`/spider/api/tasks/${row.id}/cancel`, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '操作失败');
        ElMessage.success('终止信号已发送');
        await fetchTasks();
      } catch (e) {
        if (e !== 'cancel') ElMessage.error(e.message || '操作失败');
      }
    };

    const deleteTask = async (row) => {
        if (row.status === 'running') {
            ElMessage.error('请先终止正在运行的任务！');
            return;
        }
      try {
        await ElMessageBox.confirm('确定要永久删除这个任务吗? 相关日志也会被删除。', '删除确认', {
          confirmButtonText: '确认删除',
          cancelButtonText: '取消',
          type: 'error',
        });
        const res = await fetch(`/spider/api/tasks/${row.id}`, { method: 'DELETE' });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '删除失败');
        ElMessage.success('任务已删除');
        await fetchTasks();
      } catch (e) {
        if (e !== 'cancel') ElMessage.error(e.message || '操作失败');
      }
    };

    const fetchLogs = async () => {
      if (!dialogs.logs.taskId) return;
      dialogs.logs.loading = true;
      try {
        const { page, limit } = dialogs.logs.pagination;
        const params = new URLSearchParams({ page, limit });
        if (dialogs.logs.level) params.set('level', dialogs.logs.level);
        // sync time range state with picker
        if (dialogs.logs.ts_range && dialogs.logs.ts_range.length === 2) {
          dialogs.logs.ts_start = dialogs.logs.ts_range[0];
          dialogs.logs.ts_end = dialogs.logs.ts_range[1];
        } else {
          dialogs.logs.ts_start = '';
          dialogs.logs.ts_end = '';
        }
        if (dialogs.logs.ts_start) params.set('ts_start', dialogs.logs.ts_start);
        if (dialogs.logs.ts_end) params.set('ts_end', dialogs.logs.ts_end);
        if (dialogs.logs.q) params.set('q', dialogs.logs.q);
        const res = await fetch(`/spider/api/tasks/${dialogs.logs.taskId}/logs?${params.toString()}`);
        const data = await res.json();
        if (!data.success) throw new Error(data.message || '加载失败');
        dialogs.logs.data = data.logs || [];
        dialogs.logs.pagination.total = data.pagination?.total || 0;
      } catch (e) { ElMessage.error(e.message); }
      finally { dialogs.logs.loading = false; }
    };

    const openLogs = async (row) => {
      dialogs.logs.visible = true;
      dialogs.logs.taskId = row.id;
      dialogs.logs.level = '';
      dialogs.logs.q = '';
      dialogs.logs.ts_range = null;
      dialogs.logs.ts_start = '';
      dialogs.logs.ts_end = '';
      dialogs.logs.pagination.page = 1;
      await fetchLogs();
      // Prefer SSE; if no active stream (e.g., task not running), fallback to timer
      if (!taskStream || streamTaskId !== row.id) {
        if (!logsTimer) {
          logsTimer = setInterval(() => {
            if (dialogs.logs.visible) fetchLogs(); else { clearInterval(logsTimer); logsTimer = null; }
          }, 3000);
        }
      }
    };

    const openProgress = (row) => {
      dialogs.progress.visible = true;
      dialogs.progress.taskId = row.id;
      dialogs.progress.data = {
        done_articles: row.done_articles,
        target_articles: row.target_articles,
        done_comments: row.done_comments,
        target_comments: row.target_comments,
      };
      ensureTaskStream(row.id);
      // If no stream available (not active), fallback to polling updates via fetchTasks
      if (!taskStream || streamTaskId !== row.id) {
        if (!refreshTimer) refreshTimer = setInterval(fetchTasks, 3000);
      }
    };

    const openConfig = async (row) => {
      dialogs.config.visible = true;
      dialogs.config.loading = true;
      dialogs.config.saving = false;
      dialogs.config.taskId = row.id;
      dialogs.config.status = row.status;
      dialogs.config.paused = !!row.paused;
      dialogs.config.allowHeadersEdit = false;
      dialogs.config.allowRuntimeEdit = false;
      dialogs.config.activeTab = 'headers';
      dialogs.config.data = { headers: {}, global: {} };
      dialogs.config.form = { headers: {}, global: {} };
      dialogs.config.raw = '';
      try {
        const res = await fetch(`/spider/api/tasks/${row.id}/config`);
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '加载失败');
        const headerDefaults = {
          'Cookie': '',
          'Referer': 'https://weibo.com/',
          'User-Agent': 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/138.0.0.0 Safari/537.36',
          'X-Requested-With': 'XMLHttpRequest',
          'X-XSRF-TOKEN': ''
        };
        const headers = Object.assign({}, headerDefaults, data.headers || {});
        const globalDefaults = { per_category_pages: 5, per_article_comments: 100, comments_max_workers: 8, comments_rpm: 120, comments_delay_min: 3, comments_delay_max: 6 };
        const globalCfg = Object.assign({}, globalDefaults, data.global || {});
        dialogs.config.status = data.status || row.status;
        dialogs.config.paused = !!row.paused;
        dialogs.config.allowHeadersEdit = dialogs.config.status === 'pending';
        dialogs.config.allowRuntimeEdit = dialogs.config.status === 'pending' || (dialogs.config.status === 'running' && dialogs.config.paused);
        dialogs.config.data = { headers, global: globalCfg };
        dialogs.config.form = JSON.parse(JSON.stringify(dialogs.config.data));
        dialogs.config.raw = JSON.stringify({ headers, global: globalCfg }, null, 2);
      } catch (e) {
        ElMessage.error(e.message || '加载失败');
      } finally {
        dialogs.config.loading = false;
      }
    };

    const saveConfig = async () => {
      if (!dialogs.config.taskId) return;
      const payload = {};
      if (dialogs.config.allowHeadersEdit) {
        const headersPayload = {};
        const requiredKeys = ['Cookie', 'Referer', 'User-Agent', 'X-Requested-With', 'X-XSRF-TOKEN'];
        requiredKeys.forEach((key) => {
          headersPayload[key] = (dialogs.config.form.headers?.[key] || '').trim();
        });
        if (!hasHeaders(headersPayload)) {
          ElMessage.error('Headers 配置不完整，请填写所有必需字段');
          return;
        }
        payload.headers = headersPayload;
      }
      if (dialogs.config.allowRuntimeEdit) {
        const g = dialogs.config.form.global || {};
        const clampInt = (val, min, max) => {
          const num = Number(val);
          if (Number.isNaN(num)) return min;
          if (typeof max === 'number') return Math.max(min, Math.min(max, num));
          return Math.max(min, num);
        };
        const clampFloat = (val, fallback = 0) => {
          const num = Number(val);
          return Number.isNaN(num) ? fallback : num;
        };
        if (dialogs.config.status === 'pending') {
          const sanitized = Object.assign({}, g);
          sanitized.per_category_pages = clampInt(sanitized.per_category_pages, 1);
          sanitized.per_article_comments = clampInt(sanitized.per_article_comments, 1);
          sanitized.comments_max_workers = clampInt(sanitized.comments_max_workers, 1, 20);
          sanitized.comments_rpm = clampInt(sanitized.comments_rpm, 1, 360);
          const delayMin = Math.max(0, clampFloat(sanitized.comments_delay_min, 3));
          const delayMax = Math.max(delayMin, clampFloat(sanitized.comments_delay_max, 6));
          sanitized.comments_delay_min = delayMin;
          sanitized.comments_delay_max = delayMax;
          payload.global = sanitized;
        } else if (dialogs.config.status === 'running' && dialogs.config.paused) {
          const delayMin = Math.max(0, clampFloat(g.comments_delay_min, 3));
          const delayMax = Math.max(delayMin, clampFloat(g.comments_delay_max, delayMin));
          payload.global = {
            comments_max_workers: clampInt(g.comments_max_workers, 1, 20),
            comments_rpm: clampInt(g.comments_rpm, 1, 360),
            comments_delay_min: delayMin,
            comments_delay_max: delayMax,
          };
        }
      }
      if (!payload.headers && !payload.global) {
        ElMessage.info('没有可以保存的修改');
        return;
      }
      dialogs.config.saving = true;
      try {
        const res = await fetch(`/spider/api/tasks/${dialogs.config.taskId}/config`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload)
        });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '保存失败');
        ElMessage.success(data.message || '配置已保存');
        dialogs.config.visible = false;
        await fetchTasks();
      } catch (error) {
        ElMessage.error(error.message || '保存失败');
      } finally {
        dialogs.config.saving = false;
      }
    };

    // clear timers on unload
    window.addEventListener('beforeunload', () => {
      if (refreshTimer) clearInterval(refreshTimer);
      if (logsTimer) clearInterval(logsTimer);
      closeTaskStream();
    });

    onMounted(() => {
      // Prefill from browser cache if available
      try {
        const cachedCookie = localStorage.getItem('weibo_cookie');
        const cachedXsrf = localStorage.getItem('weibo_xsrf_token');
        if (cachedCookie) form.headers['Cookie'] = cachedCookie;
        if (cachedXsrf) form.headers['X-XSRF-TOKEN'] = cachedXsrf;
      } catch (_) {}
      loadDefaults();
      fetchTasks();
    });

    // Persist Cookie and X-XSRF-TOKEN to browser cache during login
    try {
      watch(() => form.headers['Cookie'], (val) => {
        try { localStorage.setItem('weibo_cookie', val || ''); } catch (_) {}
      });
      watch(() => form.headers['X-XSRF-TOKEN'], (val) => {
        try { localStorage.setItem('weibo_xsrf_token', val || ''); } catch (_) {}
      });
      watch(() => dialogs.logs.ts_range, () => {
        if (!dialogs.logs.visible) return;
        dialogs.logs.pagination.page = 1;
        fetchLogs();
      });
    } catch (_) {}

    return {
      form,
      tasks, pagination, filters, loading, dialogs,
      isTaskRunning,
      fetchTasks, createTask, startTask, cancelTask, deleteTask,
      loadDefaults, openLogs, fetchLogs, openProgress,
      pauseTask, resumeTask, importTask, openConfig, saveConfig,
      statusText, statusTag,
    };
  }
});

app.use(ElementPlus);
app.mount('#spider-task-app');
