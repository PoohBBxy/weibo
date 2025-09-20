// announcement.js (完整最终版)

// --- 全局状态 ---
let currentPage = 1;
let currentFilters = { priority: 'all', start_date: '', end_date: '' };

// --- 核心功能函数 ---

async function fetchAndRenderAnnouncements() {
    const tbody = document.getElementById('announcement-list-tbody');
    const spinner = document.getElementById('loading-spinner');
    const noData = document.getElementById('no-data');
    if (!tbody) return;

    spinner.style.display = 'block';
    tbody.innerHTML = '';
    noData.style.display = 'none';

    const params = new URLSearchParams({ page: currentPage, ...currentFilters });
    try {
        const response = await fetch(`/announcement/api/list?${params.toString()}`);
        if (!response.ok) throw new Error('网络响应错误');
        const data = await response.json();

        if (data.announcements && data.announcements.length > 0) {
            tbody.innerHTML = data.announcements.map(item => {
                const displayedTitle = item.title.length > 40 ? item.title.substring(0, 40) + '...' : item.title;
                const contentPreview = item.content_preview;

                return `
                <tr class="announcement-item" data-id="${item.id}" style="cursor:pointer;">
                    <td class="align-middle" title="${item.title}">
                        <div>
                            ${!item.is_read ? '<span class="badge badge-primary mr-2">未读</span>' : ''}
                            <span class="${!item.is_read ? 'font-weight-bold' : ''}">${displayedTitle}</span>
                        </div>
                        <div class="text-muted small mt-1">
                            ${contentPreview}
                        </div>
                    </td>
                    <td class="align-middle">
                        <span class="priority-badge priority-${item.priority}">${item.priority === 'high' ? '高' : (item.priority === 'medium' ? '中' : '低')}</span>
                    </td>
                    <td class="text-muted align-middle">${item.author_username}</td>
                    <td class="text-muted align-middle">${item.created_at_formatted}</td>
                    <td class="text-center align-middle">
                        <button class="btn btn-sm btn-outline-primary view-detail-btn">查看详情</button>
                    </td>
                </tr>
            `;
            }).join('');
            renderPagination(data.pagination);
        } else {
            noData.style.display = 'block';
            document.getElementById('pagination-nav').innerHTML = '';
        }
    } catch (error) {
        console.error('获取公告失败:', error);
        noData.style.display = 'block';
        noData.querySelector('p').textContent = '加载失败，请刷新页面重试。';
    } finally {
        spinner.style.display = 'none';
    }
}

function renderPagination({ currentPage, totalPages }) {
    const nav = document.getElementById('pagination-nav');
    if (!nav || totalPages <= 1) {
        if(nav) nav.innerHTML = '';
        return;
    }
    let pagesHtml = '';
    for (let i = 1; i <= totalPages; i++) {
        pagesHtml += `<li class="page-item ${i === currentPage ? 'active' : ''}"><a class="page-link" href="#" data-page="${i}">${i}</a></li>`;
    }
    nav.innerHTML = `
        <ul class="pagination">
            <li class="page-item ${currentPage === 1 ? 'disabled' : ''}"><a class="page-link" href="#" data-page="${currentPage - 1}">上一页</a></li>
            ${pagesHtml}
            <li class="page-item ${currentPage === totalPages ? 'disabled' : ''}"><a class="page-link" href="#" data-page="${currentPage + 1}">下一页</a></li>
        </ul>`;
}

async function viewAnnouncementDetail(id) {
    try {
        const response = await fetch(`/announcement/api/detail/${id}`);
        if (!response.ok) throw new Error('获取详情失败');
        const data = await response.json();
        let fileHtml = '';
        if (data.file_url) {
            fileHtml = `<div class="mt-4 pt-3 border-top"><h6 class="font-weight-bold mb-2">附件</h6><a href="${data.file_full_url}" target="_blank" class="btn btn-primary btn-sm">下载附件</a></div>`;
        }
        Swal.fire({
            title: `${data.title}`,
            html: `<div class="text-left" style="line-height:1.8;"><p class="text-muted small mb-2">发布者: ${data.author_username} | ${data.created_at_formatted}</p><div class="mt-2">${data.content}</div>${fileHtml}</div>`,
            width: '56rem',
            confirmButtonText: '我已阅读',
            customClass: { popup: 'p-3', title: 'swal2-title-custom', htmlContainer: 'swal2-html-custom' }
        });
        markAsRead(id);
    } catch (error) {
        Swal.fire('错误', '加载公告详情失败，请重试。', 'error');
    }
}

async function markAsRead(id) {
    try {
        const response = await fetch('/announcement/api/mark-as-read', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: id })
        });
        if(response.ok) {
            const itemElement = document.querySelector(`.announcement-item[data-id='${id}']`);
            if (itemElement) {
                itemElement.classList.remove('unread');
                itemElement.querySelector('.font-weight-bold span')?.classList.remove('font-weight-bold');
                itemElement.querySelector('.badge.badge-primary')?.remove();
            }
            updateUnreadCount();
        }
    } catch (error) {
        console.error('标记已读失败:', error);
    }
}

export async function updateUnreadCount() {
    const countBadge = document.getElementById('unread-announcement-count');
    if (!countBadge) return;
    try {
        const response = await fetch('/announcement/api/unread-count');
        const data = await response.json();
        if (data.unread_count > 0) {
            countBadge.textContent = data.unread_count;
            countBadge.style.display = 'inline-block';
        } else {
            countBadge.style.display = 'none';
        }
    } catch (error) {
        console.error('获取未读数失败:', error);
    }
}

export async function showPopupAnnouncements() {
    try {
        const response = await fetch('/announcement/api/popup');
        const data = await response.json();
        if (data && data.length > 0) {
            const a = data[0];
            const meta = `<p class=\"text-muted small mb-2\">发布者: ${a.author_username || ''} | ${a.created_at_formatted || ''}</p>`;
            const fileHtml = a.file_full_url ? `<div class=\"mt-4 pt-3 border-top\"><h6 class=\"font-weight-bold mb-2\">附件</h6><a href=\"${a.file_full_url}\" target=\"_blank\" class=\"btn btn-primary btn-sm\">下载附件</a></div>` : '';
            Swal.fire({
                title: `${a.title}`,
                html: `<div class=\"text-left\" style=\"line-height:1.8;\">${meta}<div class=\"mt-2\">${a.content}</div>${fileHtml}</div>`,
                icon: 'info',
                width: '50rem',
                confirmButtonText: '我已阅读',
                customClass: { title: 'swal2-title-custom', htmlContainer: 'swal2-html-custom' }
            }).then(() => { markAsRead(a.id); });
        }
    } catch (error) {
        console.error('获取弹窗公告失败:', error);
    }
}

function main() {
    const loadingOverlay = document.getElementById('loading');
    if (loadingOverlay) {
        loadingOverlay.style.transition = 'opacity 0.5s';
        loadingOverlay.style.opacity = '0';
        setTimeout(() => { loadingOverlay.style.display = 'none'; }, 500);
    }
    updateUnreadCount();

    // --- 公告列表页逻辑 ---
    if (document.getElementById('filter-form')) {
        if (window.flatpickr) {
            flatpickr('.date-input', { locale: 'zh', dateFormat: 'Y/m/d', allowInput: true, disableMobile: true });
        }
        fetchAndRenderAnnouncements();

        document.getElementById('filter-form').addEventListener('submit', (e) => {
            e.preventDefault();
            currentPage = 1;
            currentFilters.priority = document.getElementById('priority-filter').value;
            currentFilters.start_date = document.getElementById('start-date-filter').value;
            currentFilters.end_date = document.getElementById('end-date-filter').value;
            fetchAndRenderAnnouncements();
        });

        // 为分页导航添加安全检查
        const paginationNav = document.getElementById('pagination-nav');
        if (paginationNav) {
            paginationNav.addEventListener('click', (e) => {
                if (e.target.tagName === 'A' && e.target.dataset.page) {
                    e.preventDefault();
                    const page = parseInt(e.target.dataset.page, 10);
                    if (page !== currentPage) {
                        currentPage = page;
                        fetchAndRenderAnnouncements();
                    }
                }
            });
        }

        // 为列表主体添加安全检查
        const tbody = document.getElementById('announcement-list-tbody');
        if (tbody) {
            tbody.addEventListener('click', (e) => {
                const targetButton = e.target.closest('.view-detail-btn');
                const targetRow = e.target.closest('.announcement-item');
                if (targetButton || targetRow) {
                    const id = targetRow.dataset.id;
                    viewAnnouncementDetail(id);
                }
            });
        }
    }

    // --- 公告发布页逻辑 ---
    if (document.getElementById('announcement-form')) {

        // 1. --- Quill编辑器图片上传处理 ---
        async function imageHandler() {
            const input = document.createElement('input');
            input.setAttribute('type', 'file');
            input.setAttribute('accept', 'image/*');
            input.click();
            input.onchange = async () => {
                const file = input.files[0];
                if (!file) return;
                const formData = new FormData();
                formData.append('image', file);
                const range = this.quill.getSelection(true);
                this.quill.insertText(range.index, '[图片上传中...]', 'user');
                try {
                    const response = await fetch('/announcement/api/upload-image', { method: 'POST', body: formData });
                    const data = await response.json();
                    this.quill.deleteText(range.index, '[图片上传中...]'.length);
                    if (data.success) {
                        this.quill.insertEmbed(range.index, 'image', data.url);
                        this.quill.setSelection(range.index + 1);
                    } else {
                        throw new Error(data.message || '上传失败');
                    }
                } catch (error) {
                    this.quill.deleteText(range.index, '[图片上传中...]'.length);
                    Swal.fire('上传失败', error.message, 'error');
                }
            };
        }

        // 2. --- 初始化Quill富文本编辑器 ---
        const quill = new Quill('#editor-container', {
            theme: 'snow',
            placeholder: '请在此输入公告的详细内容...',
            modules: {
                toolbar: {
                    container: [
                        [{ 'font': [] }], [{ 'header': [1, 2, 3, 4, 5, 6, false] }],
                        [{ 'size': ['small', false, 'large', 'huge'] }],
                        ['bold', 'italic', 'underline', 'strike'],
                        [{ 'color': [] }, { 'background': [] }],
                        ['blockquote', 'code-block'],
                        [{ 'list': 'ordered' }, { 'list': 'bullet' }],
                        [{ 'indent': '-1' }, { 'indent': '+1' }],
                        [{ 'align': [] }],
                        ['link', 'image'],
                        ['clean']
                    ],
                    handlers: { 'image': imageHandler }
                }
            }
        });

        // 3. --- 标题字数实时统计 ---
        const titleInput = document.getElementById('title');
        const titleCharCount = document.getElementById('title-char-count');
        if (titleInput && titleCharCount) {
            titleCharCount.textContent = `${titleInput.value.length} / 50`;
            titleInput.addEventListener('input', () => {
                titleCharCount.textContent = `${titleInput.value.length} / 50`;
            });
        }

        // 4. --- 编辑模式下，填充旧内容到编辑器 ---
        const initialContentContainer = document.getElementById('initial-content');
        if (initialContentContainer) {
            quill.root.innerHTML = initialContentContainer.innerHTML;
        }

        // 5. --- 定时发布模块 ---
        function initSchedulerUI() {
            const scheduleToggle = document.getElementById('schedule-toggle');
            const scheduleOptions = document.getElementById('schedule-options');
            const publishAtInput = document.getElementById('publish_at');
            if (!scheduleToggle || !scheduleOptions || !publishAtInput) return;

            const fp = window.flatpickr(publishAtInput, {
                enableTime: true,
                dateFormat: "Y-m-d H:i",
                locale: "zh",
                minDate: "today"
            });

            scheduleToggle.addEventListener('change', function() {
                if (this.checked) {
                    scheduleOptions.style.display = 'block';
                } else {
                    scheduleOptions.style.display = 'none';
                    fp.clear();
                }
            });

            const initialPublishAt = publishAtInput.dataset.initialTime;
            if (initialPublishAt) {
                scheduleToggle.checked = true;
                scheduleOptions.style.display = 'block';
                fp.setDate(initialPublishAt);
            }
        }

        // 安全地初始化定时发布模块 (轮询检查，直到 flatpickr 加载完毕)
        function initializeFlatpickrWhenReady() {
            const interval = setInterval(() => {
                if (window.flatpickr) {
                    clearInterval(interval);
                    initSchedulerUI();
                }
            }, 100);
        }
        initializeFlatpickrWhenReady();

        // 6. --- 表单提交处理 ---
        document.getElementById('announcement-form').addEventListener('submit', (e) => {
            document.getElementById('content-input').value = quill.root.innerHTML;
            if (quill.getText().trim().length === 0) {
                e.preventDefault();
                Swal.fire('错误', '公告内容不能为空！', 'error');
            }
        });

        // 7. --- 自定义文件输入框交互 ---
        const fileInput = document.querySelector('.custom-file-input');
        if (fileInput) {
            fileInput.addEventListener('change', e => {
                const fileName = e.target.files[0] ? e.target.files[0].name : '选择文件...';
                e.target.nextElementSibling.innerText = fileName;
            });
        }
    }
}

document.addEventListener('DOMContentLoaded', main);
