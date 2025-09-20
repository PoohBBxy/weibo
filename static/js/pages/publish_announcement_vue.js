const { createApp, ref, reactive, onMounted } = Vue;
const { ElMessage, ElMessageBox } = ElementPlus;

function getInit() {
  return window.__ANN_EDIT__ || {
    edit_mode: false,
    ann_id: 0,
    title: '',
    content: '',
    priority: 'medium',
    target_audience: 'all',
    show_as_popup: false,
    publish_at: '',
    role: 'user',
  };
}

const app = createApp({
  setup() {
    const init = getInit();
    const editMode = ref(!!init.edit_mode);
    const role = ref(init.role || 'user');

    const form = reactive({
      title: init.title || '',
      content: init.content || '',
      priority: init.priority || 'medium',
      target_audience: init.target_audience || 'all',
      show_as_popup: !!init.show_as_popup,
      schedule: !!init.publish_at,
      publish_at: init.publish_at || '',
      clear_reads: !!init.edit_mode, // 编辑公告时默认清除阅读情况
    });

    const rules = {
      title: [
        { required: true, message: '请输入公告标题', trigger: 'blur' },
        { min: 1, max: 50, message: '标题长度 1-50 字', trigger: 'blur' },
      ],
      content: [
        { validator: (_, v, cb) => { if (!v || v.replace(/<[^>]*>/g,'').trim().length === 0) cb(new Error('公告内容不能为空')); else cb(); }, trigger: 'change' }
      ],
    };

    const formRef = ref();
    let editor = null;
    const uploadRef = ref();

    onMounted(() => {
      // mount WangEditor
      const { createEditor, createToolbar } = window.wangEditor || {};
      if (createEditor) {
        editor = createEditor({
          selector: '#editor-container',
          html: form.content || '',
          config: {
            placeholder: '请输入公告内容...',
            MENU_CONF: {
              uploadImage: {
                server: '/announcement/api/upload-image',
                fieldName: 'image',
                maxFileSize: 5 * 1024 * 1024,
                allowedFileTypes: ['image/*'],
              },
            },
          },
          mode: 'default',
        });
        createToolbar({ selector: '#toolbar-container', editor, mode: 'default' });
        editor.on('change', () => { form.content = editor.getHtml(); });
      }

      // dark mode sync (optional)
      const obs = new MutationObserver(() => {
        const isDark = document.body.classList.contains('dark');
        document.documentElement.classList.toggle('dark', isDark);
      });
      obs.observe(document.body, { attributes: true, attributeFilter: ['class'] });
    });

    const submitting = ref(false);
    async function handleSubmit() {
      await formRef.value.validate(async (valid) => {
        if (!valid) return;
        try {
          submitting.value = true;
          const url = editMode.value
            ? `/announcement/edit/${getInit().ann_id}`
            : `/announcement/publish`;

          const fd = new FormData();
          fd.append('title', form.title);
          fd.append('content', form.content);
          fd.append('priority', form.priority);
          fd.append('target_audience', form.target_audience);
          if (form.show_as_popup) fd.append('show_as_popup', 'on');
          if (form.schedule && form.publish_at) fd.append('publish_at', form.publish_at);
          if (form.clear_reads) fd.append('clear_reads', 'on');

          // append new upload when provided (create 或 edit 更换附件)
          if (uploadRef.value && uploadRef.value.uploadFiles && uploadRef.value.uploadFiles.length > 0) {
            const raw = uploadRef.value.uploadFiles[0].raw;
            if (raw) fd.append('file', raw);
          }

          const resp = await fetch(url, { method: 'POST', body: fd });
          if (!resp.ok) throw new Error('提交失败');
          // server may redirect; we follow by replacing location to manage
          ElMessage.success(editMode.value ? '公告更新成功' : '公告发布成功');
          setTimeout(() => { window.location.href = '/announcement/manage'; }, 600);
        } catch (e) {
          ElMessage.error(e.message || '提交失败');
        } finally {
          submitting.value = false;
        }
      });
    }

    const roleTagType = () => (role.value === 'super_admin' ? 'danger' : role.value === 'admin' ? 'warning' : 'info');
    const roleText = () => (role.value === 'super_admin' ? '超级管理员' : role.value === 'admin' ? '管理员' : '普通用户');

    // Frontend upload constraints
    const accept = '.png,.jpg,.jpeg,.gif,.pdf,.doc,.docx,.xls,.xlsx,.zip,.rar';
    const maxSize = 20 * 1024 * 1024; // 20MB
    function handleUploadChange(file) {
      if (!file) return;
      const name = (file.name || '').toLowerCase();
      const typeOk = accept.split(',').some(ext => name.endsWith(ext.trim()));
      const sizeOk = file.size <= maxSize;
      if (!typeOk) {
        ElMessage.error('不支持的文件类型');
        uploadRef.value && uploadRef.value.clearFiles();
      } else if (!sizeOk) {
        ElMessage.error('文件大小不能超过 20MB');
        uploadRef.value && uploadRef.value.clearFiles();
      }
    }

    return { form, rules, formRef, handleSubmit, editMode, role, roleTagType, roleText, submitting, uploadRef, accept, handleUploadChange };
  },
  template: `
    <el-form ref="formRef" :model="form" :rules="rules" label-position="top" size="large">
      <div class="d-flex align-items-center justify-content-between mb-2">
        <div class="fine-hint">表单由管理员填写并发布</div>
        <el-tag :type="roleTagType()" effect="plain">{{ roleText() }}</el-tag>
      </div>

      <el-form-item label="公告标题" prop="title">
        <el-input v-model="form.title" maxlength="50" show-word-limit placeholder="请输入公告标题" />
      </el-form-item>

      <div class="section-title">公告内容</div>
      <el-form-item prop="content">
        <div style="width:100%">
          <div id="toolbar-container"></div>
          <div id="editor-container"></div>
        </div>
      </el-form-item>

      <el-row :gutter="16">
        <el-col :md="12" :sm="24">
          <el-form-item label="优先级">
            <el-radio-group v-model="form.priority">
              <el-radio-button label="low">低</el-radio-button>
              <el-radio-button label="medium">中</el-radio-button>
              <el-radio-button label="high">高</el-radio-button>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="弹窗提醒">
            <el-switch v-model="form.show_as_popup" />
          </el-form-item>
          <el-form-item label="上传附件（可选）">
            <el-upload ref="uploadRef" :auto-upload="false" :limit="1" drag :accept="accept" :on-change="handleUploadChange">
              <el-icon><i class="el-icon-upload"></i></el-icon>
              <div class="el-upload__text">拖拽文件到此或 <em>点击上传</em></div>
              <template #tip>
                <div class="el-upload__tip">支持图片 / PDF / Office / ZIP，最大 20MB。{{ editMode ? '如不更换，可不上传' : '' }}</div>
              </template>
            </el-upload>
          </el-form-item>
        </el-col>
        <el-col :md="12" :sm="24">
          <el-form-item label="发布对象">
            <el-select v-model="form.target_audience" style="width:100%">
              <el-option label="所有用户" value="all" />
              <el-option label="仅普通用户" value="users" />
              <el-option label="仅管理员" value="admins" />
            </el-select>
          </el-form-item>
          <el-form-item v-if="editMode" label="清除阅读情况">
            <el-switch v-model="form.clear_reads" />
            <div class="fine-hint" style="margin-top:6px">&nbsp开启后将清除该公告所有用户的已读记录</div>
          </el-form-item>
          <el-form-item label="定时发布">
            <el-switch v-model="form.schedule" />
          </el-form-item>
          <el-form-item v-if="form.schedule" label="发布时间">
            <el-date-picker v-model="form.publish_at" type="datetime" value-format="YYYY-MM-DD HH:mm" placeholder="选择发布时间" style="width:100%" />
            <div class="fine-hint" style="margin-top:6px">未到达时间将处于“待发布”状态</div>
          </el-form-item>
        </el-col>
      </el-row>

      <div class="sticky-actions form-footer">
        <el-button @click="() => window.location.href='/announcement/manage'">取消</el-button>
        <el-button type="primary" :loading="submitting" @click="handleSubmit">{{ editMode ? '更新公告' : '立即发布' }}</el-button>
      </div>
    </el-form>
  `,
});

app.use(ElementPlus);
app.mount('#publish-announcement-app');
