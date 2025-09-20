const { createApp, ref, reactive, onMounted, watch } = Vue;
const { ElMessage, ElMessageBox } = ElementPlus;
const { ArrowDown } = ElementPlusIconsVue;

const app = createApp({
    delimiters: ['[[', ']]'],
    setup() {
        // --- Main Page State ---
        const tableData = ref([]);
        const loading = ref(true);
        const filters = reactive({ q: '', priority: 'all', status: 'all', order: 'DESC', start_date: '', end_date: '' });
        const dateRange = ref([]);
        const pagination = reactive({ page: 1, size: 10, total: 0 });

        // --- Mappings ---
        const priorityMap = { high: '高', medium: '中', low: '低' };
        const statusMap = { published: '已发布', scheduled: '待发布' };
        const audienceMap = { all: '所有用户', admins: '管理员', users: '普通用户' };
        const priorityTagType = (p) => ({ high: 'danger', medium: 'warning', low: 'info' }[p] || 'primary');

        // --- Dialog States ---
        const previewDialog = reactive({ visible: false, data: null });
        const readersDialog = reactive({ visible: false, title: '', annId: null, list: [], loading: false, pagination: { current_page: 1, size: 5, total_count: 0 }});
        const unreadDialog = reactive({ visible: false, title: '', annId: null, list: [], loading: false, pagination: { current_page: 1, size: 10, total_count: 0 }});
        const batchDialog = reactive({
            visible: false, loading: false, list: [], selectedIds: [],
            q: '', priority: 'all', status: 'all', order: 'DESC', dateRange: []
        });

        // --- API & Data Fetching ---
        const fetchAnnouncements = async () => {
            loading.value = true;
            const params = new URLSearchParams({ page: pagination.page, size: pagination.size, ...filters });
            try {
                const response = await fetch(`/announcement/api/manage/list?${params.toString()}`);
                if (response.status === 401 || response.status === 403) { handleAuthError(); return; }
                const data = await response.json();
                tableData.value = data.items;
                pagination.total = data.pagination.total;
            } catch (error) { ElMessage.error('网络错误，无法加载公告数据'); }
            finally { loading.value = false; }
        };

        const performApiAction = async (url, options, successMsg) => {
            try {
                const response = await fetch(url, options);
                if (response.status === 401 || response.status === 403) { handleAuthError(); return false; }
                const data = await response.json();
                if (response.ok && data.success) {
                    ElMessage.success(successMsg || data.message);
                    return true;
                } else {
                    ElMessageBox.alert(data.message || '操作失败', '错误', { type: 'error' });
                    return false;
                }
            } catch (error) {
                ElMessageBox.alert('请求失败，请检查网络连接', '错误', { type: 'error' });
                return false;
            }
        };

        const handleAuthError = () => {
             ElMessageBox.alert('会话已过期或无权访问，请重新登录。', '提示', { confirmButtonText: '确定', callback: () => window.location.href = '/user/login' });
        }

        // --- Main Page Event Handlers ---
        const handleSearch = () => { pagination.page = 1; fetchAnnouncements(); };
        const handleReset = () => { Object.assign(filters, { q: '', priority: 'all', status: 'all', order: 'DESC', start_date: '', end_date: '' }); dateRange.value = []; pagination.page = 1; fetchAnnouncements(); };
        watch(dateRange, (newVal) => { filters.start_date = newVal ? newVal[0] : ''; filters.end_date = newVal ? newVal[1] : ''; });
        const handleDateChange = () => { pagination.page = 1; fetchAnnouncements(); };
        const handleSizeChange = (val) => { pagination.size = val; fetchAnnouncements(); };
        const handleCurrentChange = (val) => { pagination.page = val; fetchAnnouncements(); };

        // --- Table Actions ---
        const handleCommand = (command, row) => {
            const actions = {
                'preview': openPreviewDialog,
                'edit': (r) => window.location.href = `/announcement/edit/${r.id}`,
                'delete': handleDelete,
            };
            if (actions[command]) actions[command](row);
        };

        const handleDelete = (row) => {
            ElMessageBox.confirm(`此操作将永久删除公告 "${row.title}"，且无法恢复。您确定要继续吗？`, '删除公告警告', {
                confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'error',
            }).then(async () => {
                const success = await performApiAction('/announcement/api/manage/delete', {
                    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: row.id })
                }, '公告已成功删除');
                if (success) fetchAnnouncements();
            }).catch(() => {});
        };

        // --- Dialog Logic: Preview ---
        const openPreviewDialog = async (row) => {
            const response = await fetch(`/announcement/api/detail/${row.id}`);
            if (response.ok) {
                previewDialog.data = await response.json();
                previewDialog.visible = true;
            } else { ElMessage.error('获取公告详情失败'); }
        };

        // --- Dialog Logic: Readers ---
        const openReadersDialog = (row) => {
            Object.assign(readersDialog, { visible: true, title: row.title, annId: row.id, list: [], pagination: { ...readersDialog.pagination, current_page: 1 } });
            fetchReadersList();
        };
        const fetchReadersList = async () => {
            readersDialog.loading = true;
            const { annId, pagination } = readersDialog;
            const params = new URLSearchParams({ page: pagination.current_page, size: pagination.size });
            try {
                const response = await fetch(`/announcement/api/manage/readers/${annId}?${params.toString()}`);
                const data = await response.json();
                if (data.success) {
                    readersDialog.list = data.readers;
                    readersDialog.pagination.total_count = data.pagination.total_count;
                } else ElMessage.error(data.message);
            } catch(e) { ElMessage.error('获取已读列表失败'); }
            finally { readersDialog.loading = false; }
        };
        const handleReadersPageChange = (page) => { readersDialog.pagination.current_page = page; fetchReadersList(); };

        // --- Dialog Logic: Unread Readers ---
        const openUnreadDialog = (row) => {
            Object.assign(unreadDialog, { visible: true, title: row.title, annId: row.id, list: [], pagination: { ...unreadDialog.pagination, current_page: 1 }});
            fetchUnreadList();
        };
        const fetchUnreadList = async () => {
            unreadDialog.loading = true;
            const { annId, pagination } = unreadDialog;
            const params = new URLSearchParams({ page: pagination.current_page, size: pagination.size });
            try {
                const response = await fetch(`/announcement/api/manage/unread_readers/${annId}?${params.toString()}`);
                const data = await response.json();
                if (data.success) {
                    unreadDialog.list = data.unread_readers;
                    unreadDialog.pagination.total_count = data.pagination.total_count;
                } else ElMessage.error(data.message);
            } catch(e) { ElMessage.error('获取未读列表失败'); }
             finally { unreadDialog.loading = false; }
        };
        const handleUnreadPageChange = (page) => { unreadDialog.pagination.current_page = page; fetchUnreadList(); };
        const handleRemindAllUnread = async () => {
             await performApiAction(`/announcement/api/manage/remind/${unreadDialog.annId}`, { method: 'POST' }, '提醒邮件已发送');
        };

        // --- Dialog Logic: Batch Remind ---
        const openBatchDialog = () => {
            Object.assign(batchDialog, {
                q: filters.q,
                priority: filters.priority,
                status: filters.status,
                order: filters.order,
                dateRange: dateRange.value || []
            });
            batchDialog.selectedIds = [];
            batchDialog.visible = true;
            fetchBatchAnnouncements();
        };

        const fetchBatchAnnouncements = async () => {
            batchDialog.loading = true;
            const [start_date, end_date] = batchDialog.dateRange || [];
            const params = new URLSearchParams({
                page: 1, size: 50,
                q: batchDialog.q, priority: batchDialog.priority, status: batchDialog.status, order: batchDialog.order,
                start_date: start_date || '', end_date: end_date || ''
            });
            try {
                const response = await fetch(`/announcement/api/manage/list?${params.toString()}`);
                const data = await response.json();
                batchDialog.list = data.items;
            } catch (error) { ElMessage.error('加载公告失败'); }
            finally { batchDialog.loading = false; }
        };

        const resetBatchFilters = () => {
            Object.assign(batchDialog, { q: '', priority: 'all', status: 'all', order: 'DESC', dateRange: [] });
            fetchBatchAnnouncements();
        };

        const onBatchSelectionChange = (rows) => {
            batchDialog.selectedIds = rows.map(item => item.id);
        };

        const handleBatchConfirm = async () => {
            if (batchDialog.selectedIds.length === 0) return;
            const success = await performApiAction('/announcement/api/manage/remind/batch', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ ids: batchDialog.selectedIds })
            });
            if (success) {
                batchDialog.visible = false;
            }
        };

        onMounted(fetchAnnouncements);

        return {
            tableData, loading, filters, dateRange, pagination,
            priorityMap, statusMap, audienceMap, priorityTagType,
            previewDialog, readersDialog, unreadDialog, batchDialog,
            handleSearch, handleReset, handleDateChange, handleSizeChange, handleCurrentChange,
            handleCommand,
            openPreviewDialog,
            openBatchDialog, fetchBatchAnnouncements, resetBatchFilters, onBatchSelectionChange, handleBatchConfirm,
            openReadersDialog, handleReadersPageChange,
            openUnreadDialog, handleUnreadPageChange, handleRemindAllUnread,
        };
    }
});
app.component('ArrowDown', ArrowDown);
app.use(ElementPlus);
app.mount('#announcement-management-app');

