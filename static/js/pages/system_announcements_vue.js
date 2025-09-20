const { createApp, ref, reactive, onMounted, computed } = Vue;
const { ElMessage, ElLoading } = ElementPlus;

const app = createApp({
    template: `
        <div>
            <!-- 整体卡片布局 -->
            <el-card class="box-card">
                <template #header>
                    <div class="d-flex justify-content-between align-items-center">
                        <span style="font-size: 1.1rem; font-weight: 600;">公告列表</span>
                    </div>
                </template>

                <!-- 筛选区域 -->
                <el-form :model="filters" inline @submit.prevent="applyFilters" class="mb-4">
                    <el-form-item label="关键字">
                        <el-input v-model="filters.q" placeholder="标题/内容/作者..." clearable style="width: 220px;"></el-input>
                    </el-form-item>
                    <el-form-item label="优先级">
                        <!-- 修复：为 el-select 添加了明确的宽度 -->
                        <el-select v-model="filters.priority" placeholder="所有优先级" clearable style="width: 150px;">
                            <el-option label="所有" value="all"></el-option>
                            <el-option label="高" value="high"></el-option>
                            <el-option label="中" value="medium"></el-option>
                            <el-option label="低" value="low"></el-option>
                        </el-select>
                    </el-form-item>
                    <el-form-item label="发布日期">
                         <el-date-picker
                            v-model="filters.dateRange"
                            type="daterange"
                            range-separator="至"
                            start-placeholder="开始日期"
                            end-placeholder="结束日期"
                            value-format="YYYY-MM-DD"
                            style="width: 240px;">
                        </el-date-picker>
                    </el-form-item>
                    <el-form-item>
                        <el-button type="primary" @click="applyFilters">查询</el-button>
                        <el-button @click="resetFilters">重置</el-button>
                    </el-form-item>
                </el-form>

                <!-- 公告表格 -->
                <el-table :data="announcements" v-loading="loading" style="width: 100%">
                    <template #empty><el-empty description="暂无公告" /></template>
                    <el-table-column label="标题" min-width="300" show-overflow-tooltip>
                        <template #default="scope">
                            <el-badge :is-dot="!scope.row.is_read" :hidden="scope.row.is_read" style="margin-right: 8px;">
                                <el-link type="primary" @click="viewDetails(scope.row)" :underline="false" style="font-weight: 500;">
                                    {{ scope.row.title }}
                                </el-link>
                            </el-badge>
                        </template>
                    </el-table-column>
                    <el-table-column label="优先级" width="100" align="center">
                        <template #default="scope">
                            <el-tag :type="priorityTag[scope.row.priority] || 'info'" size="small">{{ priorityMap[scope.row.priority] || '未知' }}</el-tag>
                        </template>
                    </el-table-column>
                    <el-table-column prop="author_username" label="发布人" width="150" align="center"></el-table-column>
                    <el-table-column prop="created_at_formatted" label="发布时间" width="180" align="center"></el-table-column>
                    <el-table-column label="操作" width="120" align="center">
                         <template #default="scope">
                            <el-button size="small" type="primary" plain @click="viewDetails(scope.row)">查看详情</el-button>
                        </template>
                    </el-table-column>
                </el-table>

                <!-- 分页 -->
                <div class="d-flex justify-content-end mt-4" v-if="!loading && pagination.totalPages > 1">
                     <el-pagination
                        background
                        layout="total, prev, pager, next"
                        :total="pagination.totalPages * 5"
                        :current-page="pagination.currentPage"
                        :page-size="5"
                        @current-change="handlePageChange"
                    />
                </div>
            </el-card>

            <!-- 公告详情对话框 -->
            <el-dialog v-model="dialog.visible" :title="dialog.data?.title" width="60%" top="5vh">
                <div v-if="dialog.data">
                    <div class="meta mb-3 text-center border-bottom pb-3">
                        <span>发布人: {{ dialog.data.author_username }}</span> &nbsp;|&nbsp; 
                        <span>发布时间: {{ dialog.data.created_at_formatted }}</span> &nbsp;|&nbsp; 
                        <span>优先级: <el-tag size="small" :type="priorityTag[dialog.data.priority] || 'info'">{{ priorityMap[dialog.data.priority] || '未知' }}</el-tag></span>
                    </div>
                    <div class="prose" v-html="dialog.data.content"></div>
                    <div v-if="dialog.data.file_url" class="mt-4">
                        <el-divider>附件</el-divider>
                        <a :href="'/static/' + dialog.data.file_url" target="_blank" class="btn btn-soft-primary">
                           <i class="ri-download-2-line"></i> 下载附件
                        </a>
                    </div>
                </div>
                <template #footer>
                    <span class="dialog-footer">
                        <el-button type="primary" @click="dialog.visible = false">关闭</el-button>
                    </span>
                </template>
            </el-dialog>
        </div>
    `,
    setup() {
        const announcements = ref([]);
        const loading = ref(true);
        const pagination = reactive({ currentPage: 1, totalPages: 1 });
        const filters = reactive({ q: '', priority: 'all', dateRange: [] });
        const dialog = reactive({ visible: false, data: null });

        const priorityMap = { high: '高', medium: '中', low: '低' };
        const priorityTag = { high: 'danger', medium: 'warning', low: 'info' };

        const apiFetch = async (url, options = {}) => {
            try {
                const response = await fetch(url, options);
                if (response.status === 401) {
                    ElMessage.error('会话已过期，请重新登录');
                    window.location.href = '/user/login';
                    return null;
                }
                if (!response.ok) throw new Error(`HTTP Error: ${response.status}`);
                return await response.json();
            } catch (error) {
                console.error("API Fetch Error:", error);
                ElMessage.error('请求失败，请检查网络或联系管理员');
                return null;
            }
        };

        const fetchAnnouncements = async (page = 1) => {
            loading.value = true;
            const params = new URLSearchParams({
                page,
                q: filters.q,
                priority: filters.priority,
                start_date: filters.dateRange ? (filters.dateRange[0] || '') : '',
                end_date: filters.dateRange ? (filters.dateRange[1] || '') : '',
            });
            const res = await apiFetch(`/announcement/api/list?${params.toString()}`);
            if (res && res.announcements) {
                announcements.value = res.announcements;
                pagination.currentPage = res.pagination.currentPage;
                pagination.totalPages = res.pagination.totalPages;
            }
            loading.value = false;
        };

        const markAsRead = async (announcementId) => {
             // 乐观更新UI，立即移除红点
            const item = announcements.value.find(a => a.id === announcementId);
            if (item) {
                item.is_read = true;
            }
            // 发送API请求
            await apiFetch('/announcement/api/mark-as-read', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ id: announcementId })
            });
            // 可选：更新全局未读角标（如果存在）
            const unreadCounter = document.querySelector('.unread-announcement-count');
            if(unreadCounter) {
                const currentCount = parseInt(unreadCounter.textContent || '0', 10);
                if(currentCount > 0) unreadCounter.textContent = currentCount - 1;
            }
        };

        const viewDetails = (item) => {
            dialog.data = item;
            dialog.visible = true;
            if (!item.is_read) {
                markAsRead(item.id);
            }
        };

        const handlePageChange = (newPage) => {
            fetchAnnouncements(newPage);
        };

        const applyFilters = () => {
            fetchAnnouncements(1);
        };

        const resetFilters = () => {
            filters.q = '';
            filters.priority = 'all';
            filters.dateRange = [];
            fetchAnnouncements(1);
        };

        onMounted(() => {
            fetchAnnouncements();
        });

        return {
            announcements,
            loading,
            pagination,
            filters,
            dialog,
            priorityMap,
            priorityTag,
            viewDetails,
            handlePageChange,
            applyFilters,
            resetFilters,
        };
    }
});

app.use(ElementPlus);
app.mount('#system-announcements-app');

