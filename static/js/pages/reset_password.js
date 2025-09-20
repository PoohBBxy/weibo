const { createApp, reactive, ref } = Vue;
const { ElMessage } = ElementPlus;

const app = createApp({
  template: `
    <el-form ref="formRef"
             :model="form"
             :rules="rules"
             label-position="top"
             status-icon
             class="reset-form"
             @keyup.enter.native="submit">
      <el-form-item label="新密码" prop="new_password">
        <el-input v-model="form.new_password"
                  type="password"
                  show-password
                  autocomplete="new-password"
                  placeholder="至少 8 位，包含字母和数字" />
      </el-form-item>
      <el-form-item label="确认新密码" prop="confirm_password">
        <el-input v-model="form.confirm_password"
                  type="password"
                  show-password
                  autocomplete="new-password"
                  placeholder="请再次输入新密码" />
      </el-form-item>
      <div style="font-size:13px;color:#6b7280;margin-top:-6px;margin-bottom:12px;">
        密码至少 8 位，并包含字母、数字两类字符，建议添加符号提升强度。
      </div>
      <el-button type="primary" size="large" :loading="loading" @click="submit" round block>
        确认重置密码
      </el-button>
    </el-form>
  `,
  setup() {
    const host = document.getElementById('reset-app');
    const formRef = ref();
    const form = reactive({ new_password: '', confirm_password: '' });
    const loading = ref(false);
    const rules = {
      new_password: [
        {
          validator: (_, value, callback) => {
            if (!value) { callback(new Error('请输入新密码')); return; }
            if (value.length < 8 || !/[A-Za-z]/.test(value) || !/\d/.test(value)) {
              callback(new Error('至少 8 位，并包含字母和数字'));
              return;
            }
            callback();
          }, trigger: 'blur'
        }
      ],
      confirm_password: [
        {
          validator: (_, value, callback) => {
            if (!value) { callback(new Error('请再次输入新密码')); return; }
            if (value !== form.new_password) {
              callback(new Error('两次输入的密码不一致'));
              return;
            }
            callback();
          }, trigger: 'blur'
        }
      ]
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

      const body = new URLSearchParams();
      body.append('new_password', form.new_password);
      body.append('confirm_password', form.confirm_password);

      try {
        const response = await fetch(window.location.pathname, {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: body.toString()
        });

        if (response.redirected) {
          window.location.href = response.url;
          return;
        }

        if (!response.ok) {
          const text = await response.text();
          throw new Error(text || '重置密码失败，请稍后重试');
        }

        ElMessage.success('密码重置成功，正在前往登录页...');
        setTimeout(() => {
          window.location.href = '/user/login';
        }, 1200);
      } catch (err) {
        ElMessage.error(err.message || '重置失败，请稍后重试');
      } finally {
        loading.value = false;
      }
    };

    return { formRef, form, rules, loading, submit };
  }
});

for (const [name, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(name, component);
}

app.use(ElementPlus);
app.mount('#reset-app');
