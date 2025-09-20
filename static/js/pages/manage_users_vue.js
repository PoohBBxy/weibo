const { createApp, ref, reactive, onMounted, computed, watch } = Vue;
const { ElMessage, ElMessageBox } = ElementPlus;
const { Sunny, Moon } = ElementPlusIconsVue;

// --- Main User Management App ---
const app = createApp({
    delimiters: ['[[', ']]'],
    setup() {
        // --- State ---
        const tableData = ref([]);
        const loading = ref(true);
        const userRole = document.body.dataset.userRole;
        const currentUserId = parseInt(document.body.dataset.userId, 10);
        const filters = reactive({ q: '', role: 'all', status: 'all', start_date: '', end_date: '' });
        const dateRange = ref([]);
        const pagination = reactive({ page: 1, limit: 10, total: 0 });
        const sorting = reactive({ sortBy: 'id', sortOrder: 'desc' });

        // --- Dialog States ---
        const detailsDialog = reactive({ visible: false, user: null });
        const nicknameDialog = reactive({ visible: false, user: null, form: { nickname: '' } });
        const banDialog = reactive({ visible: false, user: null, form: { reason: '', details: '' } });
        const roleDialog = reactive({ visible: false, user: null, form: { newRole: '' } });

        const roleMap = { user: '普通用户', admin: '管理员', super_admin: '超级管理员' };
        const isAdminSuper = computed(() => userRole === 'super_admin');

        // --- Headless UI ---
        const generateSvgAvatar = (username, avatarUrl) => {
            if (avatarUrl) return `/static/${avatarUrl}`;
            if (!username) return '';
            const char = username.charAt(0).toUpperCase();
            const colors = ["#f44336", "#e91e63", "#9c27b0", "#673ab7", "#3f51b5", "#2196f3", "#03a9f4", "#00bcd4", "#009688", "#4caf50", "#8bc34a", "#cddc39", "#ffeb3b", "#ffc107", "#ff9800", "#ff5722", "#795548", "#607d8b"];
            const hashCode = (s) => s.split('').reduce((a, b) => { a = ((a << 5) - a) + b.charCodeAt(0); return a & a }, 0);
            const color = colors[Math.abs(hashCode(username)) % colors.length];
            const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100"><rect width="100" height="100" fill="${color}"></rect><text x="50" y="50" font-family="Arial, sans-serif" font-size="50" fill="#ffffff" text-anchor="middle" dy=".3em">${char}</text></svg>`;
            return `data:image/svg+xml;base64,${btoa(svg)}`;
        };

        // --- API & Data ---
        const fetchUsers = async () => {
            loading.value = true;
            const params = new URLSearchParams({ page: pagination.page, limit: pagination.limit, sortBy: sorting.sortBy, sortOrder: sorting.sortOrder, ...filters });
            try {
                const response = await fetch(`/user-management/api/users?${params.toString()}`);
                if (response.status === 401) { ElMessageBox.alert('会话已过期或账户被禁用，请重新登录。', '提示', { confirmButtonText: '确定', callback: () => window.location.href = '/user/login' }); return; }
                const data = await response.json();
                if (data.success) { tableData.value = data.users; pagination.total = data.pagination.total_records; } else { ElMessage.error(data.message || '获取用户列表失败'); }
            } catch (error) { ElMessage.error('网络错误，无法加载用户数据'); } finally { loading.value = false; }
        };
        const performApiAction = async (url, options, successMsg) => {
            try {
                const response = await fetch(url, options);
                if (response.status === 401) { ElMessageBox.alert('会话已过期或账户被禁用，请重新登录。', '提示', { confirmButtonText: '确定', callback: () => window.location.href = '/user/login' }); return false; }
                const data = await response.json();
                if (response.ok && data.success) { ElMessage.success(successMsg || data.message); fetchUsers(); return true; }
                else { ElMessageBox.alert(data.message || '操作失败', '错误', { type: 'error' }); return false; }
            } catch (error) { ElMessageBox.alert('请求失败，请检查网络连接', '错误', { type: 'error' }); return false; }
        };

        // --- Event Handlers ---
        const handleSearch = () => { pagination.page = 1; fetchUsers(); };
        const handleReset = () => { Object.assign(filters, { q: '', role: 'all', status: 'all', start_date: '', end_date: '' }); dateRange.value = []; pagination.page = 1; fetchUsers(); };
        watch(dateRange, (newVal) => { filters.start_date = newVal ? newVal[0] : ''; filters.end_date = newVal ? newVal[1] : ''; });
        const handleDateChange = () => { pagination.page = 1; fetchUsers(); }
        const handleSortChange = ({ prop, order }) => { sorting.sortBy = prop; sorting.sortOrder = order === 'ascending' ? 'asc' : 'desc'; fetchUsers(); };
        const handleSizeChange = (val) => { pagination.limit = val; fetchUsers(); };
        const handleCurrentChange = (val) => { pagination.page = val; fetchUsers(); };

        // --- Permission Checks ---
        const canEditNickname = (targetUser) => !!targetUser; // Anyone can edit any nickname for now
        const canPerformAction = (targetUser) => {
            if (!targetUser) return false;
            if (targetUser.id === currentUserId) return false; // Cannot operate on oneself
            if (targetUser.role === 'super_admin') return false; // Cannot operate on super admins
            if (userRole === 'admin' && targetUser.role === 'admin') return false; // Admins cannot operate on other admins
            return true;
        };
        const canChangeRole = (targetUser) => userRole === 'super_admin' && canPerformAction(targetUser);
        const canDelete = (targetUser) => userRole === 'super_admin' && canPerformAction(targetUser);
        const canPerformAnyAction = (targetUser) => canEditNickname(targetUser) || canPerformAction(targetUser) || canDelete(targetUser);


        // --- Actions ---
        const handleCommand = (command, row) => {
            const actions = {
                'editNickname': openNicknameDialog, 'ban': openBanDialog, 'unban': handleUnban,
                'resetPassword': handleResetPassword, 'delete': handleDelete, 'changeRole': openRoleDialog,
            };
            if (actions[command]) actions[command](row);
        };
        const showDetails = (row) => { detailsDialog.user = row; detailsDialog.visible = true; };
        const openNicknameDialog = (row) => { nicknameDialog.user = row; nicknameDialog.form.nickname = row.nickname || ''; nicknameDialog.visible = true; };
        const submitNicknameUpdate = async () => {
            const success = await performApiAction('/user-management/api/user/update', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: nicknameDialog.user.id, nickname: nicknameDialog.form.nickname })
            }, '用户昵称更新成功');
            if (success) nicknameDialog.visible = false;
        };
        const openBanDialog = (row) => { banDialog.user = row; banDialog.visible = true; banDialog.form.reason = ''; banDialog.form.details = ''; };
        const submitBan = async () => {
            if (!banDialog.form.reason) return ElMessage.warning('请选择一个封禁原因');
            if (banDialog.form.reason === '其他' && !banDialog.form.details.trim()) return ElMessage.warning('选择“其他”作为原因时，必须填写详细说明');
            const payload = { id: banDialog.user.id, status: 'disabled', ban_reason: banDialog.form.reason, ban_details: banDialog.form.details };
            const success = await performApiAction('/user-management/api/user/update', {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
            }, '用户已封禁');
            if (success) banDialog.visible = false;
        };
        const handleUnban = (row) => {
            ElMessageBox.confirm(`确认要解封用户 "${row.username}" 吗？`, '解封用户', {
                confirmButtonText: '确认解封', cancelButtonText: '取消', type: 'info',
            }).then(() => performApiAction('/user-management/api/user/update', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: row.id, status: 'active' })
            }, '用户已解封')).catch(() => {});
        };
        const handleDelete = (row) => {
            ElMessageBox.confirm(`此操作将永久删除用户 "${row.username}"，且无法恢复。您确定要继续吗？`, '删除用户警告', {
                confirmButtonText: '确认删除', cancelButtonText: '取消', type: 'error',
            }).then(() => performApiAction('/user-management/api/user/delete', {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: row.id })
            }, '用户已成功删除')).catch(() => {});
        };

        // --- Role Change Logic ---
        const openRoleDialog = (row) => {
            roleDialog.user = row;
            roleDialog.form.newRole = row.role;
            roleDialog.visible = true;
        };
        const submitRoleUpdate = async () => {
            const { user, form } = roleDialog;
            if (user.role === form.newRole) {
                return ElMessage.info('角色未发生变化');
            }
            const success = await performApiAction('/user-management/api/user/update', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: user.id, role: form.newRole })
            }, '用户角色更新成功');
            if (success) roleDialog.visible = false;
        };

        // --- Password Reset Logic (Unchanged) ---
        const handleResetPassword = async (user) => {
            if (user.email) {
                const result = await ElMessageBox.confirm(`为 "${user.username}" 重置密码`, '请选择重置方式', { distinguishCancelAndClose: true, confirmButtonText: '发送重置邮件', cancelButtonText: '生成随机密码', type: 'question' }).then(action => 'email').catch(action => action === 'cancel' ? 'generate' : null);
                if(result) { const data = await fetchResetPassword(user.id, result); if (data && data.new_password) showGeneratedPassword(user.username, data.new_password); }
            } else { ElMessageBox.confirm(`该用户未绑定邮箱，系统将为其生成一个随机密码。`, `为 "${user.username}" 重置密码`, { confirmButtonText: '确认生成', cancelButtonText: '取消', type: 'warning' }).then(async () => { const data = await fetchResetPassword(user.id, 'generate'); if (data && data.new_password) showGeneratedPassword(user.username, data.new_password); }).catch(() => {}); }
        };
        const fetchResetPassword = async (id, method) => {
            try {
                const response = await fetch('/user-management/api/user/reset-password', { method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({ id, reset_method: method }) });
                if (response.status === 401) { ElMessageBox.alert('会话已过期或账户被禁用，请重新登录。', '提示', { confirmButtonText: '确定', callback: () => window.location.href = '/user/login' }); return; }
                const data = await response.json();
                if(data.success){ if(!data.new_password) ElMessage.success(data.message); return data; }
                else { ElMessageBox.alert(data.message || '操作失败', '错误', { type: 'error' }); }
            } catch (e) { ElMessageBox.alert('请求失败，请检查网络连接', '错误', { type: 'error' }); }
            return null;
        }
        const showGeneratedPassword = (username, password) => { ElMessageBox.alert(`已为用户 <strong>${username}</strong> 生成新密码: <br/><br/> <div class="el-input"><input class="el-input__inner" value="${password}" readonly></div><br/> 请安全地分发给用户。`, '密码已重置', { dangerouslyUseHTMLString: true, confirmButtonText: '好的' }); }


        // --- Utils ---
        const exportCsv = () => { const params = new URLSearchParams(filters); window.location.href = `/user-management/api/users/export?${params.toString()}`; };
        const roleTagType = (role) => ({ super_admin: 'warning', admin: 'success', user: 'primary' }[role] || 'primary');
        const maskEmail = (email) => { if (!email || !email.includes('@')) return '—'; const [name, domain] = email.split('@'); const maskedName = name.length > 2 ? name[0] + '***' + name[name.length-1] : name[0] + '***'; return `${maskedName}@${domain}`; };

        onMounted(fetchUsers);

        return {
            tableData, loading, filters, dateRange, pagination, isAdminSuper, roleMap,
            detailsDialog, nicknameDialog, banDialog, roleDialog,
            handleSearch, handleReset, handleDateChange, handleSortChange, handleSizeChange, handleCurrentChange,
            handleCommand, exportCsv, roleTagType, maskEmail, generateSvgAvatar,
            showDetails, submitNicknameUpdate, submitBan, submitRoleUpdate,
            canEditNickname, canPerformAction, canChangeRole, canDelete, canPerformAnyAction
        };
    }
});
for (const [key, component] of Object.entries(ElementPlusIconsVue)) { app.component(key, component) }
app.use(ElementPlus);
app.mount('#user-management-app');