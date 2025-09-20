const { createApp, reactive, ref } = Vue;
const { ElMessage } = ElementPlus;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

const app = createApp({
  template: `
    <el-form ref="formRef"
             :model="form"
             :rules="rules"
             label-position="top"
             class="forgot-form"
             @keyup.enter.native="submit">
      <el-form-item label="注册邮箱" prop="email">
        <el-input v-model="form.email"
                  name="email"
                  autocomplete="email"
                  placeholder="请输入您的邮箱" />
      </el-form-item>
      <div style="font-size:13px;color:#6b7280;margin:-4px 0 16px;">
        我们会向该地址发送重置链接，请在 30 分钟内完成操作。
      </div>
      <el-button class="forgot-submit" type="primary" size="large" round :loading="loading" @click="submit">
        发送重置邮件
      </el-button>
    </el-form>
  `,
  setup() {
    const formRef = ref();
    const form = reactive({ email: '' });
    const loading = ref(false);
    const rules = {
      email: [
        {
          validator: (_, value, callback) => {
            const val = (value || '').trim();
            if (!val) {
              callback(new Error('请输入注册邮箱'));
              return;
            }
            if (!EMAIL_PATTERN.test(val)) {
              callback(new Error('邮箱格式不正确'));
              return;
            }
            callback();
          }, trigger: ['blur', 'change']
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

      const payload = new URLSearchParams();
      payload.append('email', form.email.trim());

      try {
        const response = await fetch('/user/forgot-password', {
          method: 'POST',
          headers: { 'Content-Type': 'application/x-www-form-urlencoded' },
          body: payload.toString()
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
        ElMessage.error(err.message || '发送失败，请稍后重试');
      } finally {
        loading.value = false;
      }
    };

    return { formRef, form, rules, loading, submit };
  }
});

for (const [key, component] of Object.entries(ElementPlusIconsVue)) {
  app.component(key, component);
}

app.use(ElementPlus);
app.mount('#forgot-app');
