const { createApp, ref, reactive, onBeforeUnmount } = Vue;
const { ElMessage } = ElementPlus;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function useCountdown() {
  const timers = {};
  const values = reactive({ login: 0, register: 0 });

  const start = (key, seconds = 60) => {
    if (timers[key]) clearInterval(timers[key]);
    values[key] = seconds;
    timers[key] = setInterval(() => {
      values[key] = Math.max(values[key] - 1, 0);
      if (values[key] === 0) {
        clearInterval(timers[key]);
        timers[key] = null;
      }
    }, 1000);
  };

  const clearAll = () => {
    Object.keys(timers).forEach((key) => {
      if (timers[key]) {
        clearInterval(timers[key]);
        timers[key] = null;
      }
    });
  };

  return { values, start, clearAll };
}

const app = createApp({
  template: `
    <div class="auth-app">
      <el-tabs v-model="loginSubTab" stretch class="auth-main-tabs">
        <el-tab-pane name="password" label="密码登录">
          <el-form ref="passwordFormRef"
                   :model="passwordForm"
                   :rules="passwordRules"
                   label-position="top"
                   method="post"
                   action="/user/login"
                   class="auth-el-form">
            <el-form-item label="用户名 / 邮箱" prop="login_identifier">
              <el-input v-model="passwordForm.login_identifier"
                        name="login_identifier"
                        autocomplete="username"
                        clearable
                        placeholder="请输入用户名或邮箱" />
            </el-form-item>
            <el-form-item label="密码" prop="password">
              <el-input v-model="passwordForm.password"
                        name="password"
                        type="password"
                        show-password
                        autocomplete="current-password"
                        placeholder="请输入登录密码" />
            </el-form-item>
            <div class="auth-form-actions">
              <el-button type="primary" round :loading="loading.password" @click="submitPasswordLogin">
                登录
              </el-button>
              <div style="display:flex;justify-content:space-between;font-size:13px;color:#64748b;">
                <span><a href="/user/forgot-password" class="auth-footer-link">忘记密码？找回</a></span>
                <span><a href="/user/register" class="auth-footer-link">没有账号？注册</a></span>
              </div>
            </div>
          </el-form>
        </el-tab-pane>
        <el-tab-pane name="code" label="邮箱验证码登录">
          <el-form ref="codeFormRef"
                   :model="codeLoginForm"
                   :rules="codeLoginRules"
                   label-position="top"
                   method="post"
                   action="/user/login-with-code"
                   class="auth-el-form">
            <el-form-item label="注册邮箱 *" prop="email">
              <el-input v-model="codeLoginForm.email"
                        name="email"
                        autocomplete="email"
                        clearable
                        placeholder="请输入注册邮箱" />
            </el-form-item>
            <el-form-item label="验证码 *" prop="verification_code">
              <div class="auth-row">
                <el-input v-model="codeLoginForm.verification_code"
                          name="verification_code"
                          maxlength="6"
                          autocomplete="one-time-code"
                          placeholder="请输入6位验证码" />
                <el-button class="code-button"
                           type="primary"
                           plain
                           :disabled="countdown.values.login > 0"
                           @click="sendLoginCode">
                  <template v-if="countdown.values.login === 0">发送验证码</template>
                  <template v-else>{{ countdown.values.login }}s 后重发</template>
                </el-button>
              </div>
            </el-form-item>
            <div class="auth-form-actions">
              <el-button type="primary" round :loading="loading.code" @click="submitCodeLogin">
                验证并登录
              </el-button>
              <div class="auth-form-links">
                <span><a href="/user/forgot-password" class="auth-footer-link">忘记密码？找回</a></span>
                <span><a href="/user/register" class="auth-footer-link">没有账号？注册</a></span>
              </div>
            </div>
          </el-form>
        </el-tab-pane>
      </el-tabs>
      <el-dialog v-if="banDialog.enabled" v-model="banDialog.visible" width="480px" :title="banDialog.title">
        <div class="ban-dialog">
          <el-alert type="error" show-icon title="账户暂不可用" :closable="false" class="ban-dialog-alert" />
          <p class="ban-dialog-text">原因：<strong>{{ banDialog.reason }}</strong></p>
          <p v-if="banDialog.details" class="ban-dialog-text">{{ banDialog.details }}</p>
          <p class="ban-dialog-text" style="color:#64748b;">如有疑问，可点击“提交申诉”获取人工协助。</p>
        </div>
        <template #footer>
          <el-button @click="banDialog.visible = false">我知道了</el-button>
          <el-button type="primary" @click="openAppeal">提交申诉</el-button>
        </template>
      </el-dialog>
    </div>
  `,
  setup() {
    const host = document.getElementById('auth-app');
    const startMode = host?.dataset?.mode === 'register' ? 'register' : 'login';
    let banData = null;
    try {
        banData = host?.dataset?.ban ? JSON.parse(host.dataset.ban || '{}') : null;
    } catch (err) {
        banData = null;
    }

    const loginSubTab = ref('password');

    const passwordFormRef = ref();
    const codeFormRef = ref();

    const passwordForm = reactive({
      login_identifier: '',
      password: ''
    });

    const codeLoginForm = reactive({
      email: '',
      verification_code: ''
    });

    const loading = reactive({ password: false, code: false });
    const countdown = useCountdown();

    const banDialog = reactive({
      enabled: !!banData,
      visible: !!banData,
      title: (banData && (banData.title || '账户限制提醒')) || '账户限制提醒',
      reason: (banData && banData.reason) || '',
      details: (banData && banData.details) || '',
      appealUrl: (banData && banData.appeal_url) || ''
    });

    const validateEmail = (rule, value, callback) => {
      const val = (value || '').trim();
      if (!val) {
        callback(new Error('请输入邮箱'));
        return;
      }
      if (!EMAIL_PATTERN.test(val)) {
        callback(new Error('请输入有效的邮箱地址'));
        return;
      }
      callback();
    };

    const validateCode = (rule, value, callback) => {
      const val = (value || '').trim();
      if (!val) {
        callback(new Error('请输入验证码'));
        return;
      }
      if (!/^\d{6}$/.test(val)) {
        callback(new Error('验证码需要为6位数字'));
        return;
      }
      callback();
    };

    const validatePassword = (rule, value, callback) => {
      const val = value || '';
      if (!val) {
        callback(new Error('请输入密码'));
        return;
      }
      if (val.length < 8 || !/[A-Za-z]/.test(val) || !/\d/.test(val)) {
        callback(new Error('至少8位并包含字母与数字'));
        return;
      }
      callback();
    };

    const passwordRules = {
      login_identifier: [{ required: true, message: '请输入用户名或邮箱', trigger: 'blur' }],
      password: [{ required: true, message: '请输入密码', trigger: 'blur' }]
    };

    const codeLoginRules = {
      email: [
        { validator: validateEmail, trigger: ['blur', 'change'] }
      ],
      verification_code: [
        { validator: validateCode, trigger: ['blur', 'change'] }
      ]
    };

    const submitPasswordLogin = async () => {
      if (!passwordFormRef.value) return;
      try {
        await passwordFormRef.value.validate();
      } catch (err) {
        return;
      }
      if (loading.password) return;
      loading.password = true;
      passwordFormRef.value.$el.submit();
    };

    const submitCodeLogin = async () => {
      if (!codeFormRef.value) return;
      try {
        await codeFormRef.value.validate();
      } catch (err) {
        return;
      }
      if (loading.code) return;
      loading.code = true;
      codeFormRef.value.$el.submit();
    };

    const requestCode = async (email, scope) => {
      const trimmed = (email || '').trim();
      if (!EMAIL_PATTERN.test(trimmed)) {
        ElMessage.warning('请输入有效的邮箱地址');
        return false;
      }
      try {
        const response = await fetch('/user/send-verification-code', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: trimmed })
        });
        const data = await response.json();
        if (!response.ok || !data.success) {
          throw new Error(data.message || '验证码发送失败，请稍后重试');
        }
        ElMessage.success(data.message || '验证码已发送，请注意查收');
        countdown.start(scope);
        return true;
      } catch (err) {
        ElMessage.error(err.message || '验证码发送失败');
        return false;
      }
    };

    const sendLoginCode = async () => {
      if (countdown.values.login > 0) return;
      await requestCode(codeLoginForm.email, 'login');
    };

    const resendLoginCode = async () => {
      if (countdown.values.login > 0) return;
      await sendLoginCode();
    };

    const openAppeal = () => {
      const target = banDialog.appealUrl || 'mailto:wang88776@foxmail.com?subject=账户申诉';
      window.open(target, '_blank');
    };

    onBeforeUnmount(() => {
      countdown.clearAll();
    });

    return {
      loginSubTab,
      passwordFormRef,
      codeFormRef,
      passwordForm,
      codeLoginForm,
      passwordRules,
      codeLoginRules,
      loading,
      countdown,
      submitPasswordLogin,
      submitCodeLogin,
      sendLoginCode,
      resendLoginCode,
      banDialog,
      openAppeal
    };
  }
});

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component);
}

app.use(ElementPlus);
app.mount('#auth-app');
