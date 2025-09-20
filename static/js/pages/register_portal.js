const { createApp, reactive, ref, onBeforeUnmount } = Vue;
const { ElMessage } = ElementPlus;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function useCountdown() {
  const timers = {};
  const values = reactive({ register: 0 });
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
  const clearAll = () => Object.keys(timers).forEach(key => {
    if (timers[key]) {
      clearInterval(timers[key]);
      timers[key] = null;
    }
  });
  return { values, start, clearAll };
}

const app = createApp({
  template: `
    <el-form ref="formRef"
             :model="form"
             :rules="rules"
             label-position="top"
             class="register-form">
      <el-form-item label="用户名 *" prop="username">
        <el-input v-model="form.username"
                  name="username"
                  maxlength="32"
                  placeholder="请输入用户名" />
      </el-form-item>
      <el-form-item label="昵称 (可选)" prop="nickname">
        <el-input v-model="form.nickname"
                  name="nickname"
                  maxlength="32"
                  placeholder="用于展示的昵称" />
      </el-form-item>
      <el-form-item label="电子邮箱 *" prop="email">
        <el-input v-model="form.email"
                  name="email"
                  autocomplete="email"
                  placeholder="请输入常用邮箱" />
      </el-form-item>
      <el-form-item label="邮箱验证码 *" prop="verification_code">
        <div class="register-row">
          <el-input v-model="form.verification_code"
                    name="verification_code"
                    maxlength="6"
                    placeholder="请输入邮件中的6位验证码" />
          <el-button class="code-button"
                     type="primary"
                     plain
                     :disabled="countdown.values.register > 0"
                     @click="sendCode">
            <template v-if="countdown.values.register === 0">发送验证码</template>
            <template v-else>{{ countdown.values.register }}s 后重发</template>
          </el-button>
        </div>
      </el-form-item>
      <el-form-item label="密码 *" prop="password">
        <el-input v-model="form.password"
                  name="password"
                  type="password"
                  show-password
                  autocomplete="new-password"
                  placeholder="至少8位，包含字母和数字" />
      </el-form-item>
      <el-form-item label="确认密码 *" prop="confirmPassword">
        <el-input v-model="form.confirmPassword"
                  name="checkPassword"
                  type="password"
                  show-password
                  autocomplete="new-password"
                  placeholder="请再次输入密码" />
      </el-form-item>
      <div class="register-hint">建议密码包含字母、数字及符号，提升账户安全。</div>
      <el-button class="register-submit" type="primary" size="large" round :loading="loading" @click="submit">
        创建账号
      </el-button>
    </el-form>
  `,
  setup() {
    const host = document.getElementById('register-app');
    let prefill = {};
    try {
      prefill = host?.dataset?.prefill ? JSON.parse(host.dataset.prefill || '{}') : {};
    } catch (err) {
      prefill = {};
    }
    let banData = null;
    try {
      banData = host?.dataset?.ban ? JSON.parse(host.dataset.ban || '{}') : null;
    } catch (err) {
      banData = null;
    }

    const formRef = ref();
    const form = reactive({
      username: '',
      nickname: '',
      email: '',
      verification_code: '',
      password: '',
      confirmPassword: ''
    });
    Object.assign(form, prefill || {});
    const loading = ref(false);
    const countdown = useCountdown();

    const validateEmail = (_, value, callback) => {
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

    const validatePassword = (_, value, callback) => {
      if (!value) {
        callback(new Error('请输入密码'));
        return;
      }
      if (value.length < 8 || !/[A-Za-z]/.test(value) || !/\d/.test(value)) {
        callback(new Error('至少8位，并包含字母和数字'));
        return;
      }
      callback();
    };

    const validateNickname = (_, value, callback) => {
      if (!value) {
        callback();
        return;
      }
      if (value.trim().length === 0) {
        callback(new Error('昵称不能全为空格'));
        return;
      }
      callback();
    };

    const rules = {
      username: [
        { required: true, message: '请输入用户名', trigger: 'blur' },
        { min: 3, max: 32, message: '用户名长度需 3~32 字符', trigger: 'blur' }
      ],
      nickname: [
        { validator: validateNickname, trigger: 'blur' }
      ],
      email: [
        { validator: validateEmail, trigger: ['blur', 'change'] }
      ],
      verification_code: [
        {
          validator: (_, value, callback) => {
            const val = (value || '').trim();
            if (!val) {
              callback(new Error('请输入邮箱验证码'));
              return;
            }
            if (!/^\d{6}$/.test(val)) {
              callback(new Error('验证码需要为6位数字'));
              return;
            }
            callback();
          }, trigger: ['blur', 'change']
        }
      ],
      password: [{ validator: validatePassword, trigger: 'blur' }],
      confirmPassword: [
        {
          validator: (_, value, callback) => {
            if (!value) {
              callback(new Error('请再次输入密码'));
              return;
            }
            if (value !== form.password) {
              callback(new Error('两次输入的密码不一致'));
              return;
            }
            callback();
          }, trigger: 'blur'
        }
      ]
    };

    const sendCode = async () => {
      if (countdown.values.register > 0) return;
      const trimmed = (form.email || '').trim();
      if (!EMAIL_PATTERN.test(trimmed)) {
        ElMessage.warning('请输入有效的邮箱地址');
        return;
      }
      try {
        const res = await fetch('/user/send-verification-code', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: trimmed })
        });
        const data = await res.json();
        if (!res.ok || !data.success) {
          throw new Error(data.message || '验证码发送失败');
        }
        ElMessage.success(data.message || '验证码已发送，请查收邮箱');
        countdown.start('register');
      } catch (err) {
        ElMessage.error(err.message || '验证码发送失败');
      }
    };

    const submit = async () => {
      if (!formRef.value) return;
      try {
        await formRef.value.validate();
      } catch (_) {
        return;
      }
      if (loading.value) return;
      loading.value = true;

      const formData = new URLSearchParams();
      Object.entries(form).forEach(([key, value]) => {
        if (key === 'confirmPassword') {
          formData.append('checkPassword', value);
        }
        formData.append(key, value);
      });

      try {
        const response = await fetch('/user/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: formData.toString()
        });

        if (response.redirected) {
          window.location.href = response.url;
          return;
        }

        const html = await response.text();
        document.open();
        document.write(html);
        document.close();
      } catch (err) {
        ElMessage.error(err.message || '注册失败，请稍后重试');
      } finally {
        loading.value = false;
      }
    };

    if (banData) {
      const message = `原因：${banData.reason || '管理员未提供原因。'}<br>${banData.details || ''}`;
      ElementPlus.ElMessageBox.alert(message, banData.title || '注册受限', {
        type: 'error',
        dangerouslyUseHTMLString: true,
        confirmButtonText: '我知道了',
        cancelButtonText: '提交申诉',
        showCancelButton: true,
        callback: (action) => {
          if (action === 'cancel') {
            const target = banData.appeal_url || 'mailto:wang88776@foxmail.com?subject=账户申诉';
            window.open(target, '_blank');
          }
        }
      });
    }

    onBeforeUnmount(() => countdown.clearAll());

    return { formRef, form, rules, loading, countdown, sendCode, submit };
  }
});

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component);
}

app.use(ElementPlus);
app.mount('#register-app');
