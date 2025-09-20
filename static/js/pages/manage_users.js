document.addEventListener('DOMContentLoaded', () => {
    // --- 状态管理 ---
    const appState = {
        filters: { q: '', role: 'all', status: 'all', start_date: '', end_date: '' },
        pagination: { page: 1, limit: 10, total_pages: 1 },
        sorting: { column: 'id', order: 'desc' },
        selectedUserIds: new Set(),
        isLoading: false,
        currentAdminRole: document.body.dataset.userRole,
        usersDataCache: new Map(),
    };

    // --- DOM 元素缓存 ---
    const elements = {
        keywordInput: document.getElementById('keyword-input'),
        clearKeywordBtn: document.getElementById('clear-keyword-btn'),
        searchBtn: document.getElementById('search-btn'),
        resetBtn: document.getElementById('reset-btn'),
        roleFilter: document.getElementById('role-filter'),
        statusFilter: document.getElementById('status-filter'),
        dateRangePicker: document.getElementById('date-range-picker'),
        tableBody: document.getElementById('users-tbody'),
        paginationNav: document.getElementById('pagination-nav'),
        tableHeader: document.querySelector('.table thead'),
        selectAllCheckbox: document.getElementById('select-all-checkbox'),
        batchActionsBar: document.getElementById('batch-actions-bar'),
        selectionCount: document.getElementById('selection-count'),
        exportCsvBtn: document.getElementById('export-csv-btn'),
        emptyState: document.getElementById('empty-state'),
        clearFiltersBtn: document.getElementById('clear-filters-btn'),
        filterForm: document.getElementById('filter-form'),
    };

    // --- 初始化 ---
    const datePicker = flatpickr(elements.dateRangePicker, {
        mode: 'range',
        dateFormat: 'Y-m-d',
        locale: 'zh',
        onChange: (selectedDates) => {
            appState.filters.start_date = selectedDates[0] ? flatpickr.formatDate(selectedDates[0], 'Y-m-d') : '';
            appState.filters.end_date = selectedDates[1] ? flatpickr.formatDate(selectedDates[1], 'Y-m-d') : '';
        }
    });

    // --- 工具函数 ---
    const debounce = (func, delay) => { let t; return (...args) => { clearTimeout(t); t = setTimeout(() => func.apply(this, args), delay); }; };
    const showToast = (title, icon = 'success') => { Swal.mixin({ toast: true, position: 'top-end', showConfirmButton: false, timer: 3000, timerProgressBar: true, didOpen:t=>t.addEventListener('mouseenter',Swal.stopTimer),didClose:t=>t.addEventListener('mouseleave',Swal.resumeTimer) }).fire({ icon, title }); };
    const roleMap = { user: '普通用户', admin: '管理员', super_admin: '超级管理员' };

    function generateSvgAvatar(username) {
        const char = username.charAt(0).toUpperCase();
        const colors = ["#f44336", "#e91e63", "#9c27b0", "#673ab7", "#3f51b5", "#2196f3", "#03a9f4", "#00bcd4", "#009688", "#4caf50", "#8bc34a", "#cddc39", "#ffeb3b", "#ffc107", "#ff9800", "#ff5722", "#795548", "#607d8b"];
        const hashCode = (s) => s.split('').reduce((a, b) => { a = ((a << 5) - a) + b.charCodeAt(0); return a & a }, 0);
        const color = colors[Math.abs(hashCode(username)) % colors.length];

        const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100" viewBox="0 0 100 100">
                        <rect width="100" height="100" fill="${color}"></rect>
                        <text x="50" y="50" font-family="Arial, sans-serif" font-size="50" fill="#ffffff" text-anchor="middle" dy=".3em">${char}</text>
                    </svg>`;
        return `data:image/svg+xml;base64,${btoa(svg)}`;
    }

    async function handleUnauthorized(response) {
        if (response.status === 401) {
            const data = await response.json();
            Swal.fire({ title: '操作中断', text: data.message || '您的账户已被禁用或会话已过期。', icon: 'warning', confirmButtonText: '重新登录', allowOutsideClick: false }).then(() => window.location.href = '/user/login');
            return true;
        }
        return false;
    }

    // --- API 调用 ---
    async function fetchUsers() {
        if (appState.isLoading) return;
        appState.isLoading = true;
        updateSortIndicators();
        renderSkeleton();
        const params = new URLSearchParams({
            page: appState.pagination.page,
            limit: appState.pagination.limit,
            sortBy: appState.sorting.column,
            sortOrder: appState.sorting.order,
            ...appState.filters
        });
        try {
            const response = await fetch(`/user-management/api/users?${params.toString()}`);
            if (await handleUnauthorized(response)) return;
            if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`);
            const data = await response.json();
            if (data.success) {
                appState.pagination = data.pagination;
                appState.usersDataCache.clear();
                data.users.forEach(u => appState.usersDataCache.set(u.id.toString(), u));
                renderTable(data.users);
                renderPagination();
            } else { showToast(data.message || '获取数据失败', 'error'); renderErrorState(); }
        } catch (error) { console.error('获取用户列表失败:', error); renderErrorState(); }
        finally { appState.isLoading = false; }
    }

    async function performAction(url, options, successMsg) {
        try {
            const response = await fetch(url, options);
            if (await handleUnauthorized(response)) return;
            const data = await response.json();
            if (response.ok && data.success) {
                showToast(successMsg || data.message);
                resetSelection();
                fetchUsers();
            } else { Swal.fire('操作失败', data.message || '发生未知错误', 'error'); }
        } catch (error) { Swal.fire('请求失败', '请检查网络连接并重试', 'error'); }
    }

    // --- 渲染函数 ---
    function renderTable(users) {
        elements.tableBody.innerHTML = '';
        elements.emptyState.style.display = users.length === 0 ? 'flex' : 'none';
        if (users.length === 0) { renderPagination(); return; }
        users.forEach(user => {
            const tr = document.createElement('tr');
            tr.dataset.userId = user.id;
            const roleBadgeClass = `role-badge-${user.role}`;
            const deleteButtonHtml = appState.currentAdminRole === 'super_admin' && user.role !== 'super_admin'
                ? `<a href="#" class="action-btn text-danger" data-action="delete">删除</a>`
                : '';

            tr.innerHTML = `
                <td><input type="checkbox" class="row-checkbox" data-id="${user.id}"></td>
                <td class="tabular-nums">${user.id}</td>
                <td>${user.username}</td>
                <td title="${user.nickname || '无'}">${user.nickname || '—'}</td>
                <td class="ellipsis-cell" title="${user.email || '无'}">${user.email || '—'}</td>
                <td><span class="badge ${roleBadgeClass}">${roleMap[user.role] || user.role}</span></td>
                <td><span class="badge ${user.status === 'active' ? 'status-badge-active' : 'status-badge-disabled'}">${user.status === 'active' ? '正常' : '已禁用'}</span></td>
                <td class="tabular-nums">${user.createTime}</td>
                <td class="action-btn-group">
                    <a href="#" class="action-btn" data-action="edit">用户详情</a>
                    <a href="#" class="action-btn" data-action="reset-password">重置密码</a>
                    ${deleteButtonHtml}
                </td>`;
            elements.tableBody.appendChild(tr);
        });
        updateSelectionState();
    }

    function updateSortIndicators() {
        elements.tableHeader.querySelectorAll('th[data-sortable="true"]').forEach(th => {
            th.classList.remove('sort-asc', 'sort-desc');
            const indicator = th.querySelector('.sort-indicator') || document.createElement('span');
            indicator.className = 'sort-indicator';
            if (!th.querySelector('.sort-indicator')) {
                th.appendChild(indicator);
            }
            if (th.dataset.column === appState.sorting.column) {
                th.classList.add(`sort-${appState.sorting.order}`);
            }
        });
    }

    function renderSkeleton() {
        elements.tableBody.innerHTML = '';
        elements.emptyState.style.display = 'none';
        const template = document.getElementById('skeleton-row-template');
        for (let i = 0; i < appState.pagination.limit; i++) {
            elements.tableBody.appendChild(template.content.cloneNode(true));
        }
    }

    function renderErrorState() {
        elements.tableBody.innerHTML = '';
        elements.emptyState.style.display = 'flex';
        const textElement = elements.emptyState.querySelector('p');
        if (textElement) textElement.textContent = '数据加载失败, 请检查网络或联系管理员。';
        const buttonElement = elements.emptyState.querySelector('a');
        if(buttonElement) buttonElement.textContent = '点击重试';
    }

    function renderPagination() {
        const { page, total_pages } = appState.pagination;
        elements.paginationNav.innerHTML = '';
        if (total_pages <= 1) return;
        let html = `<ul class="pagination mb-0">`;
        html += `<li class="page-item ${page === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-page="${page - 1}">‹</a></li>`;
        const pageRange = 2;
        let startPage = Math.max(1, page - pageRange);
        let endPage = Math.min(total_pages, page + pageRange);
        if (startPage > 1) html += `<li class="page-item"><a class="page-link" href="#" data-page="1">1</a></li>`;
        if (startPage > 2) html += `<li class="page-item disabled"><span class="page-link">...</span></li>`;
        for (let i = startPage; i <= endPage; i++) {
            html += `<li class="page-item ${i === page ? 'active' : ''}"><a class="page-link" href="#" data-page="${i}">${i}</a></li>`;
        }
        if (endPage < total_pages - 1) html += `<li class="page-item disabled"><span class="page-link">...</span></li>`;
        if (endPage < total_pages) html += `<li class="page-item"><a class="page-link" href="#" data-page="${total_pages}">${total_pages}</a></li>`;
        html += `<li class="page-item ${page === total_pages ? 'disabled' : ''}"><a class="page-link" href="#" data-page="${page + 1}">›</a></li>`;
        html += `</ul>`;
        elements.paginationNav.innerHTML = html;
    }

    // --- 交互处理 ---
    const debouncedFetch = debounce(() => { appState.pagination.page = 1; fetchUsers(); }, 350);

    function handleFilterChange() {
        appState.filters.q = elements.keywordInput.value.trim();
        appState.filters.role = elements.roleFilter.value;
        appState.filters.status = elements.statusFilter.value;
        debouncedFetch();
    }

    function resetFilters() {
        elements.filterForm.reset();
        datePicker.clear();
        appState.filters = { q: '', role: 'all', status: 'all', start_date: '', end_date: '' };
        elements.keywordInput.dispatchEvent(new Event('input'));
        handleFilterChange();
    }

    function updateSelectionState() {
        const rowCheckboxes = elements.tableBody.querySelectorAll('.row-checkbox');
        const selectedCount = appState.selectedUserIds.size;
        elements.selectionCount.textContent = `已选 ${selectedCount} 项`;
        elements.batchActionsBar.style.display = selectedCount > 0 ? 'flex' : 'none';
        if (rowCheckboxes.length > 0) {
            elements.selectAllCheckbox.checked = selectedCount === rowCheckboxes.length;
            elements.selectAllCheckbox.indeterminate = selectedCount > 0 && selectedCount < rowCheckboxes.length;
        } else {
            elements.selectAllCheckbox.checked = false;
            elements.selectAllCheckbox.indeterminate = false;
        }
        rowCheckboxes.forEach(cb => cb.checked = appState.selectedUserIds.has(cb.dataset.id));
    }

    function resetSelection() { appState.selectedUserIds.clear(); updateSelectionState(); }

    function handleBatchAction(action) {
        const ids = Array.from(appState.selectedUserIds);
        if (ids.length === 0) return showToast('请至少选择一项', 'warning');
        const actionText = { enable: '启用', disable: '禁用', delete: '删除' }[action];
        Swal.fire({ title: `确认批量${actionText}吗？`, text: `将对选中的 ${ids.length} 个用户执行此操作。`, icon: 'warning', showCancelButton: true, confirmButtonText: '确认', cancelButtonText: '取消', confirmButtonColor: action === 'delete' ? '#F56C6C' : '#3085d6' })
        .then(result => {
            if (result.isConfirmed) {
                performAction('/user-management/api/users/batch-action', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ ids, action }) }, `批量${actionText}成功`);
            }
        });
    }

    function handleRowAction(action, userId) {
        const user = appState.usersDataCache.get(userId.toString());
        if (!user) return;
        switch (action) {
            case 'edit': showEditModal(user); break;
            case 'reset-password': confirmResetPassword(user); break;
            case 'delete': confirmDelete(user); break;
        }
    }

    function showEditModal(user) {
        const avatarUrl = user.avatar ? `/static/${user.avatar}` : generateSvgAvatar(user.username);

        const roleOptionsForSuperAdmin = `
            <div class="form-group">
                <label for="swal-role">用户角色</label>
                <div class="select-wrap">
                    <select id="swal-role" class="form-control">
                    <option value="user" ${user.role === 'user' ? 'selected' : ''}>普通用户</option>
                    <option value="admin" ${user.role === 'admin' ? 'selected' : ''}>管理员</option>
                  </select>
                </div>
            </div>`;

        Swal.fire({
            title: `用户详情`,
            html: `
            <div class="user-details-modal-container">
                <div class="modal-left-column">
                    <img src="${avatarUrl}" class="details-avatar" alt="用户头像">
                    <h5 class="details-username">${user.username}</h5>
                    <div class="details-info-grid">
                        <div class="details-info-item">
                            <strong>ID</strong>
                            <span>${user.id}</span>
                        </div>
                        <div class="details-info-item">
                            <strong>角色</strong>
                            <span>${roleMap[user.role] || user.role}</span>
                        </div>
                         <div class="details-info-item">
                            <strong>状态</strong>
                            <span>${user.status === 'active' ? '正常' : '已禁用'}</span>
                        </div>
                        <div class="details-info-item">
                            <strong>注册时间</strong>
                            <span>${user.createTime}</span>
                        </div>
                    </div>
                </div>
                <div class="modal-right-column">
                    <div class="form-group">
                        <label for="swal-nickname">昵称</label>
                        <input id="swal-nickname" class="form-control" value="${user.nickname || ''}" placeholder="未设置昵称">
                    </div>
                    <div class="form-group">
                          <label>电子邮箱</label>
                          <div style="display:flex; gap:.5rem; align-items:center;">
                              <input id="swal-email" class="form-control"
                                     value="${user.email || '未设置'}"
                                     readonly title="${user.email || ''}">
                          </div>
                        </div>
                    <div class="form-group">
                        <label for="swal-status">账户状态</label>
                        <div class="select-wrap">
                            <select id="swal-status" class="form-control">
                            <option value="active" ${user.status === 'active' ? 'selected' : ''}>正常</option>
                            <option value="disabled" ${user.status === 'disabled' ? 'selected' : ''}>禁用</option>
                        </select>
                        </div>
                    </div>
                    ${appState.currentAdminRole === 'super_admin' && user.role !== 'super_admin' ? roleOptionsForSuperAdmin : ''}
                </div>
            </div>
            <div class="modal-actions-bar">
                <button id="view-logs-btn" class="btn btn-sm btn-outline-info" disabled>查看操作日志</button>
            </div>`,
            confirmButtonText: '保存',
            width: 640,
            showCancelButton: true,
            cancelButtonText: '取消',
            focusConfirm: false,
            customClass: { popup: 'user-details-popup' },
            preConfirm: () => {
                const nickname = document.getElementById('swal-nickname').value;
                const status = document.getElementById('swal-status').value;
                const roleSelect = document.getElementById('swal-role');
                const role = roleSelect ? roleSelect.value : user.role;

                const hasChanges = (nickname !== (user.nickname || '')) || (status !== user.status) || (roleSelect && role !== user.role);

                if (!hasChanges) {
                    Swal.showValidationMessage('未检测到任何修改');
                    return false;
                }

                return {
                    id: user.id,
                    nickname,
                    status,
                    role: roleSelect ? role : undefined
                };
            }
        }).then(result => {
            if (result.isConfirmed) {
                performAction('/user-management/api/user/update', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(result.value)
                }, '用户信息更新成功');
            }
        });
    }

    function confirmResetPassword(user) {
        const showGeneratedPassword = (password) => {
            Swal.fire({
                title: '密码已重置！',
                html: `
                    <p>已为用户 <strong>${user.username}</strong> 生成新的随机密码。</p>
                    <p>请安全地复制并分发给用户：</p>
                    <div style="position: relative; margin-top: 1rem;">
                        <input id="swal-generated-password" type="text" value="${password}" readonly 
                               style="width: 80%; padding: 8px; border: 1px solid #ddd; border-radius: 4px; font-family: monospace; text-align: center;">
                        <button id="swal-copy-btn" style="padding: 8px 12px; margin-left: 8px; border: 1px solid #007bff; background: #007bff; color: white; border-radius: 4px; cursor: pointer;">复制</button>
                    </div>`,
                icon: 'success',
                didOpen: () => {
                    const copyBtn = document.getElementById('swal-copy-btn');
                    const passwordInput = document.getElementById('swal-generated-password');
                    copyBtn.addEventListener('click', () => {
                        passwordInput.select();
                        document.execCommand('copy');
                        copyBtn.textContent = '已复制!';
                        setTimeout(() => { copyBtn.textContent = '复制'; }, 2000);
                    });
                }
            });
        };

        const executeReset = async (method) => {
            try {
                const response = await fetch('/user-management/api/user/reset-password', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ id: user.id, reset_method: method })
                });

                if (await handleUnauthorized(response)) return;

                const data = await response.json();
                if (data.success) {
                    if (data.new_password) {
                        showGeneratedPassword(data.new_password);
                    } else {
                        showToast(data.message);
                    }
                } else {
                    Swal.fire('操作失败', data.message || '发生未知错误', 'error');
                }
            } catch (error) {
                Swal.fire('请求失败', '请检查网络连接并重试', 'error');
            }
        };

        if (user.email) {
            Swal.fire({
                title: `为 "${user.username}" 重置密码`,
                text: "该用户已绑定邮箱，请选择重置方式：",
                icon: 'question',
                showDenyButton: true,
                showCancelButton: true,
                confirmButtonText: '发送重置邮件',
                denyButtonText: '生成随机密码',
                cancelButtonText: '取消',
            }).then((result) => {
                if (result.isConfirmed) {
                    executeReset('email');
                } else if (result.isDenied) {
                    executeReset('generate');
                }
            });
        } else {
            Swal.fire({
                title: `确认重置 "${user.username}" 的密码吗？`,
                text: "该用户未绑定邮箱，系统将直接生成一个随机密码。",
                icon: 'warning',
                showCancelButton: true,
                confirmButtonText: '确认生成',
                cancelButtonText: '取消'
            }).then((result) => {
                if (result.isConfirmed) {
                    executeReset('generate');
                }
            });
        }
    }

    function confirmDelete(user) {
        Swal.fire({ title: `确认删除用户 "${user.username}" 吗？`, text: "此操作不可逆，将永久删除该用户！", icon: 'error', showCancelButton: true, confirmButtonText: '确认删除', confirmButtonColor: '#F56C6C', cancelButtonText: '取消' })
        .then(result => {
            if (result.isConfirmed) {
                performAction('/user-management/api/user/delete', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id: user.id }) }, '用户已删除');
            }
        });
    }

    // --- 事件绑定 ---
    elements.filterForm.addEventListener('submit', (e) => { e.preventDefault(); handleFilterChange(); });
    elements.keywordInput.addEventListener('input', (e) => { elements.clearKeywordBtn.style.display = e.target.value ? 'block' : 'none'; debouncedFetch(); });
    elements.clearKeywordBtn.addEventListener('click', () => { elements.keywordInput.value = ''; elements.clearKeywordBtn.style.display = 'none'; handleFilterChange(); });
    elements.resetBtn.addEventListener('click', resetFilters);
    elements.clearFiltersBtn.addEventListener('click', (e) => {
        e.preventDefault();
        if (elements.emptyState.querySelector('p').textContent.includes('失败')) {
            fetchUsers();
        } else {
            resetFilters();
        }
    });
    elements.roleFilter.addEventListener('change', handleFilterChange);
    elements.statusFilter.addEventListener('change', handleFilterChange);
    datePicker.config.onClose.push(handleFilterChange);

    elements.paginationNav.addEventListener('click', (e) => {
        const link = e.target.closest('a[data-page]');
        if (link && !link.parentElement.classList.contains('disabled')) {
            e.preventDefault();
            const page = parseInt(link.dataset.page, 10);
            if (page && appState.pagination.page !== page) { appState.pagination.page = page; fetchUsers(); }
        }
    });

    elements.selectAllCheckbox.addEventListener('change', (e) => {
        const isChecked = e.target.checked;
        elements.tableBody.querySelectorAll('.row-checkbox').forEach(cb => {
            if (isChecked) appState.selectedUserIds.add(cb.dataset.id);
            else appState.selectedUserIds.delete(cb.dataset.id);
        });
        updateSelectionState();
    });

    elements.tableBody.addEventListener('change', (e) => {
        if (e.target.classList.contains('row-checkbox')) {
            const id = e.target.dataset.id;
            if (e.target.checked) appState.selectedUserIds.add(id);
            else appState.selectedUserIds.delete(id);
            updateSelectionState();
        }
    });

    elements.batchActionsBar.addEventListener('click', (e) => {
        const btn = e.target.closest('button[data-action]');
        if (btn) handleBatchAction(btn.dataset.action);
    });

    elements.tableBody.addEventListener('click', (e) => {
        const actionBtn = e.target.closest('[data-action]');
        if (actionBtn) {
            e.preventDefault();
            const action = actionBtn.dataset.action;
            const userId = actionBtn.closest('tr').dataset.userId;
            handleRowAction(action, userId);
        }
    });

    elements.tableHeader.addEventListener('click', e => {
        const header = e.target.closest('th[data-sortable="true"]');
        if (!header) return;

        const column = header.dataset.column;
        if (appState.sorting.column === column) {
            appState.sorting.order = appState.sorting.order === 'asc' ? 'desc' : 'asc';
        } else {
            appState.sorting.column = column;
            appState.sorting.order = 'desc';
        }
        appState.pagination.page = 1;
        fetchUsers();
    });

    elements.exportCsvBtn.addEventListener('click', () => {
         const params = new URLSearchParams(appState.filters);
         window.location.href = `/user-management/api/users/export?${params.toString()}`;
    });

    // --- 启动 ---
    fetchUsers();
});