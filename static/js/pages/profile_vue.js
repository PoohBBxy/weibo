const { createApp, ref, reactive, onMounted } = Vue;
const { ElMessage, ElMessageBox } = ElementPlus; // 确保导入 ElMessageBox

createApp({
  setup() {
    const init = window.__PROFILE__ || {};
    const roleTextMap = { super_admin: '超级管理员', admin: '管理员', user: '普通用户' };
    const form = reactive({
      username: init.username || '',
      nickname: init.nickname || '',
      email: init.email || '',
      roleText: roleTextMap[init.role] || '普通用户',
      verification_code: ''
    });
    const uploadRef = ref();
    const sending = ref(false);
    const count = ref(0);
    const emailDialog = reactive({ visible: false, code: '' });
    const pwdDialog = reactive({ visible: false, old_password: '', new_password: '', confirm_password: '', code: '', sending: false, count: 0 });

    function handleAvatarUploadClick() {
        ElMessageBox.alert('该功能正在维护中，暂时无法上传头像。', '功能提示', {
            confirmButtonText: '好的',
            type: 'info',
        });
        return false; // 阻止默认的上传行为
    }

    async function sendCode() {
      if (!form.email) { ElMessage.warning('请先填写邮箱'); return; }
      try {
        sending.value = true;
        const res = await fetch('/user/send-verification-code', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: form.email }) });
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '发送失败');
        ElMessage.success('验证码已发送');
        count.value = 60; const timer = setInterval(() => { count.value--; if (count.value <= 0) clearInterval(timer); }, 1000);
      } catch (e) { ElMessage.error(e.message); }
      finally { sending.value = false; }
    }

    function openEmailDialog() { emailDialog.visible = true; emailDialog.code = form.verification_code || ''; }
    function applyEmailCode() { form.verification_code = emailDialog.code || ''; emailDialog.visible = false; }

    async function submitProfile() {
      try {
        const fd = new FormData();
        fd.append('nickname', form.nickname || '');
        fd.append('email', form.email || '');
        fd.append('verification_code', form.verification_code || '');
        // 由于功能维护，不再尝试附加文件
        // if (uploadRef.value && uploadRef.value.uploadFiles?.length > 0) {
        //   const raw = uploadRef.value.uploadFiles[0].raw; if (raw) fd.append('avatar', raw);
        // }
        const res = await fetch('/user/profile/update', { method: 'POST', headers: { 'X-Requested-With': 'XMLHttpRequest' }, body: fd });
        if (res.redirected) { window.location.href = res.url; return; }
        const data = await res.json();
        if (!res.ok || !data.success) throw new Error(data.message || '保存失败');
        const tip = data.avatar_updated ? '头像更新成功' : '资料更新成功';
        ElMessage.success(data.message || tip);

        setTimeout(() => window.location.reload(), 800);
      } catch (e) { ElMessage.error(e.message); }
    }

    const accept = null;
    function onUploadChange(file) {
      // 既然功能被禁用，这个函数可以保留以备将来使用，但不会被触发
      // const ok = accept.split(',').some(ext => (file.name || '').toLowerCase().endsWith(ext));
      // if (!ok) { ElMessage.error('不支持的头像类型'); uploadRef.value?.clearFiles(); }
    }

    async function sendPwdCode() {
      try {
        pwdDialog.sending = true;
        const res = await fetch('/user/send-verification-code', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ email: init.email || '' }) });
        const data = await res.json(); if (!res.ok || !data.success) throw new Error(data.message || '发送失败');
        ElMessage.success('验证码已发送'); pwdDialog.count = 60; const t = setInterval(()=>{ pwdDialog.count--; if(pwdDialog.count<=0) clearInterval(t); }, 1000);
      } catch(e){ ElMessage.error(e.message); } finally { pwdDialog.sending = false; }
    }

    async function submitPassword(){
      try{
        const fd = new FormData();
        fd.append('old_password', pwdDialog.old_password);
        fd.append('new_password', pwdDialog.new_password);
        fd.append('confirm_password', pwdDialog.confirm_password);
        fd.append('verification_code', pwdDialog.code);
        const res = await fetch('/user/password/update',{ method:'POST', body: fd });
        if (!res.redirected && !res.ok) throw new Error('更新失败');
        window.location.href = '/user/profile';
      }catch(e){ ElMessage.error(e.message); }
    }

    return { form, uploadRef, sendCode, count, sending, submitProfile, accept, onUploadChange, emailDialog, openEmailDialog, applyEmailCode, pwdDialog, sendPwdCode, submitPassword, handleAvatarUploadClick };
  },
  template: `
    <el-card>
      <template #header><h5 class="mb-0">编辑个人资料</h5></template>
      <el-form label-position="top">
        <div style="display:flex;justify-content:center;margin-bottom:12px">
          <el-upload ref="uploadRef" :auto-upload="false" :limit="1" list-type="picture-card" :accept="accept" :on-change="onUploadChange" :before-upload="handleAvatarUploadClick">
            <span>上传头像</span>
          </el-upload>
        </div>
        <el-row :gutter="16">
          <el-col :md="12" :sm="24"><el-form-item label="用户名"><el-input v-model="form.username" disabled /></el-form-item></el-col>
          <el-col :md="12" :sm="24"><el-form-item label="用户角色"><el-input v-model="form.roleText" disabled /></el-form-item></el-col>
          <el-col :md="12" :sm="24"><el-form-item label="昵称"><el-input v-model="form.nickname" placeholder="请输入昵称" /></el-form-item></el-col>
          <el-col :md="12" :sm="24"><el-form-item label="电子邮箱"><div style="display:flex;gap:8px;width:100%"><el-input v-model="form.email" placeholder="请输入邮箱" /><el-button @click="openEmailDialog">验证邮箱</el-button></div></el-form-item></el-col>
          <el-col :span="24" class="d-flex justify-content-between">
            <div class="meta-hint">注册时间：${(window.__PROFILE__ && window.__PROFILE__.create_time) || ''} ｜ 状态：${(window.__PROFILE__ && window.__PROFILE__.status) === 'disabled' ? '已禁用' : '正常'}</div>
            <div>
              <el-button @click="pwdDialog.visible=true">修改密码</el-button>
              <el-button type="primary" @click="submitProfile">保存更改</el-button>
            </div>
          </el-col>
        </el-row>
      </el-form>

      <!-- 邮箱验证码弹窗 -->
      <el-dialog v-model="emailDialog.visible" title="邮箱验证" width="420px">
        <div class="meta-hint mb-2">验证码将发送到：${(window.__PROFILE__ && window.__PROFILE__.email) || ''}（或上方邮箱）</div>
        <div style="display:flex;gap:8px">
          <el-input v-model="emailDialog.code" placeholder="请输入验证码" />
          <el-button type="primary" @click="sendCode" :disabled="sending || count>0">{{ count>0 ? count + 's' : '发送验证码' }}</el-button>
        </div>
        <template #footer>
          <el-button @click="emailDialog.visible=false">取消</el-button>
          <el-button type="primary" @click="applyEmailCode">确定</el-button>
        </template>
      </el-dialog>

      <!-- 修改密码弹窗 -->
      <el-dialog v-model="pwdDialog.visible" title="修改密码" width="460px">
        <el-form label-position="top">
          <el-form-item label="旧密码"><el-input v-model="pwdDialog.old_password" show-password placeholder="请输入当前密码" /></el-form-item>
          <el-form-item label="新密码"><el-input v-model="pwdDialog.new_password" show-password placeholder="请输入新密码" /></el-form-item>
          <el-form-item label="确认新密码"><el-input v-model="pwdDialog.confirm_password" show-password placeholder="请再次输入新密码" /></el-form-item>
          <div class="meta-hint mb-2">至少 8 位且包含字母和数字</div>
          <div style="display:flex;gap:8px">
            <el-input v-model="pwdDialog.code" placeholder="邮箱验证码" />
            <el-button type="primary" @click="sendPwdCode" :disabled="pwdDialog.sending || pwdDialog.count>0">{{ pwdDialog.count>0 ? pwdDialog.count + 's' : '发送验证码' }}</el-button>
          </div>
        </el-form>
        <template #footer>
          <el-button @click="pwdDialog.visible=false">取消</el-button>
          <el-button type="primary" @click="submitPassword">更新密码</el-button>
        </template>
      </el-dialog>
    </el-card>
  `,
}).use(ElementPlus).mount('#profile-app');
