console.log('user_auth_handler.js script is loaded.');
/**
 * 处理需要邮箱验证码的表单提交 (用于注册和修改密码)
 * @param {HTMLFormElement} form - 目标表单元素
 * @param {string} email - 用于接收验证码的邮箱地址
 */
async function handleFormSubmitWithVerification(form, email) {
    // 弹出 Swal 输入框让用户输入验证码
    const { value: code } = await Swal.fire({
        title: '请输入邮箱验证码',
        text: `我们已向 ${email} 发送了一个6位数验证码`,
        input: 'text',
        inputLabel: '验证码',
        inputPlaceholder: '请输入6位验证码',
        inputAttributes: {
            maxlength: 6,
            autocapitalize: 'off',
            autocorrect: 'off'
        },
        showCancelButton: true,
        confirmButtonText: '确认',
        cancelButtonText: '取消',
        showLoaderOnConfirm: true,
        preConfirm: (inputCode) => {
            if (!/^\d{6}$/.test(inputCode)) {
                Swal.showValidationMessage('请输入6位数字验证码');
            }
            return inputCode;
        },
        allowOutsideClick: () => !Swal.isLoading()
    });

    // 如果用户输入了验证码 (点击了确认)
    if (code) {
        // 创建一个隐藏的 input 来存放验证码
        const hiddenInput = document.createElement('input');
        hiddenInput.type = 'hidden';
        hiddenInput.name = 'verification_code';
        hiddenInput.value = code;
        form.appendChild(hiddenInput);

        // 提交表单
        form.submit();
    }
}


/**
 * 发送验证码到指定邮箱
 * @param {string} email - 邮箱地址
 * @param {HTMLButtonElement} button - 点击的按钮元素，用于控制状态
 */
async function sendVerificationCode(email, button) {
    // 禁用按钮并显示加载状态
    const originalText = button.innerHTML;
    button.disabled = true;
    button.innerHTML = `<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> 发送中...`;

    try {
        const response = await fetch('/user/send-verification-code', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json',
            },
            body: JSON.stringify({ email: email })
        });

        const data = await response.json();

        if (!response.ok) {
            throw new Error(data.message || '发送失败，请重试');
        }

        Swal.fire({
            icon: 'success',
            title: '发送成功',
            text: data.message,
            timer: 2000,
            showConfirmButton: false
        });

        // 启动倒计时
        let countdown = 60;
        button.innerHTML = `${countdown}s 后重发`;
        const interval = setInterval(() => {
            countdown--;
            if (countdown > 0) {
                button.innerHTML = `${countdown}s 后重发`;
            } else {
                clearInterval(interval);
                button.innerHTML = originalText;
                button.disabled = false;
            }
        }, 1000);

    } catch (error) {
        Swal.fire({
            icon: 'error',
            title: '发送失败',
            text: error.message,
        });
        button.innerHTML = originalText;
        button.disabled = false;
    }
}


// --- 事件监听 ---
// 所有代码都必须在这个函数内部，以确保页面元素加载完毕
document.addEventListener('DOMContentLoaded', function() {
    console.log('DOM fully loaded. Attaching event listeners...');

    // 注册页面的逻辑
    const registerForm = document.getElementById('register-form');
    if (registerForm) {
        const sendCodeBtn = document.getElementById('send-code-btn');
        const emailInput = document.getElementById('email-input');

        sendCodeBtn.addEventListener('mousedown', function(event) {
            event.preventDefault();
            event.stopPropagation();
            console.log('Register page "Send Code" button mousedown event handled.');

            const email = emailInput.value.trim();
            if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
                if (document.activeElement) document.activeElement.blur();
                Swal.fire('错误', '请输入有效的电子邮箱地址', 'error');
                return;
            }
            sendVerificationCode(email, this);
        });

        registerForm.addEventListener('submit', function(event) {
            event.preventDefault();
            const email = emailInput.value.trim();
            handleFormSubmitWithVerification(this, email);
        });
    }

    // 登录页验证码逻辑
    const sendLoginCodeBtn = document.getElementById('send-login-code-btn');
    if (sendLoginCodeBtn) {
        const loginEmailInput = document.getElementById('login-email-input');

        sendLoginCodeBtn.addEventListener('mousedown', function(event) {
            event.preventDefault();
            event.stopPropagation();
            console.log('Login page "Send Code" button mousedown event handled.');

            const email = loginEmailInput.value.trim();
            if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
                if (document.activeElement) document.activeElement.blur();
                Swal.fire('错误', '请输入有效的电子邮箱地址', 'error');
                return;
            }
            sendVerificationCode(email, this);
        });
    }

    // 个人中心修改密码逻辑
    const updatePasswordForm = document.getElementById('update-password-form');
    if (updatePasswordForm) {
        updatePasswordForm.addEventListener('submit', function(event) {
            // 1. 阻止表单的默认提交行为
            event.preventDefault();
            const form = this; // 保存对表单的引用
            const userEmail = form.dataset.email;

            if (!userEmail) {
                Swal.fire('操作失败', '无法获取您的邮箱地址，请刷新页面重试。', 'error');
                return;
            }

            const submitButton = form.querySelector('button[type="submit"]');
            const originalButtonHTML = submitButton.innerHTML;

            // 禁用按钮并显示加载状态
            submitButton.disabled = true;
            submitButton.innerHTML = `<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> 正在发送...`;

            // 2. 第一步：先通过 fetch 发送验证码
            fetch('/user/send-verification-code', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: userEmail })
            })
            .then(response => {
                if (!response.ok) {
                    // 如果发送失败，则解析错误信息并抛出
                    return response.json().then(err => { throw new Error(err.message || '验证码发送失败，请重试'); });
                }
                return response.json();
            })
            .then(data => {
                // 恢复按钮状态
                submitButton.innerHTML = originalButtonHTML;
                submitButton.disabled = false;

                // 3. 第二步：验证码发送成功后，弹出输入框让用户输入
                return Swal.fire({
                    title: '请输入邮箱验证码',
                    text: `我们已向 ${userEmail} 发送了一个6位数验证码`,
                    input: 'text',
                    inputLabel: '验证码',
                    inputPlaceholder: '请输入6位验证码',
                    inputAttributes: {
                        maxlength: 6,
                        autocapitalize: 'off',
                        autocorrect: 'off'
                    },
                    showCancelButton: true,
                    confirmButtonText: '确认并更新密码',
                    cancelButtonText: '取消',
                    preConfirm: (inputCode) => {
                        if (!/^\d{6}$/.test(inputCode)) {
                            Swal.showValidationMessage('请输入6位数字验证码');
                        }
                        return inputCode;
                    },
                    allowOutsideClick: () => false
                });
            })
            .then((result) => {
                // 4. 第三步：如果用户输入了验证码 (点击了确认)
                if (result.isConfirmed && result.value) {
                    const code = result.value;
                    // 创建一个隐藏的 input 来存放验证码
                    const hiddenInput = document.createElement('input');
                    hiddenInput.type = 'hidden';
                    hiddenInput.name = 'verification_code';
                    hiddenInput.value = code;
                    form.appendChild(hiddenInput);

                    // 最终提交表单
                    form.submit();
                }
            })
            .catch(error => {
                // 如果过程中任何一步失败（例如发送失败），则显示错误
                Swal.fire({
                    icon: 'error',
                    title: '操作失败',
                    text: error.message,
                });
                // 恢复按钮状态
                submitButton.innerHTML = originalButtonHTML;
                submitButton.disabled = false;
            });
        });
    }

    // --- 新增：个人中心更新个人资料（特别是邮箱）的逻辑 ---
    const updateProfileForm = document.getElementById('update-profile-form');
    if (updateProfileForm) {
        updateProfileForm.addEventListener('submit', function(event) {
            const form = this;
            const originalEmail = form.dataset.originalEmail;
            const newEmailInput = form.querySelector('#email');
            const newEmail = newEmailInput.value.trim();

            // 如果邮箱没有被修改，则直接提交，不走验证流程
            if (newEmail === originalEmail) {
                return;
            }

            // 如果邮箱被修改了，则阻止默认提交行为
            event.preventDefault();

            // 检查新邮箱格式是否有效
            if (!newEmail || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(newEmail)) {
                 Swal.fire('错误', '请输入一个有效的电子邮箱地址', 'error');
                 return;
            }

            // 确定验证码应该发送到哪个邮箱
            // 如果原邮箱存在，发送到原邮箱；如果原邮箱为空，发送到新填写的邮箱
            const verificationTargetEmail = originalEmail ? originalEmail : newEmail;
            const promptText = originalEmail
                ? `为验证您的身份，我们已向您的原邮箱 ${originalEmail} 发送了一个验证码。`
                : `我们将向您的新邮箱 ${newEmail} 发送一个验证码以完成绑定。`;

            const submitButton = form.querySelector('button[type="submit"]');
            const originalButtonHTML = submitButton.innerHTML;

            // 禁用按钮并显示加载状态
            submitButton.disabled = true;
            submitButton.innerHTML = `<span class="spinner-border spinner-border-sm" role="status" aria-hidden="true"></span> 正在发送...`;

            // 1. 发送验证码
            fetch('/user/send-verification-code', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ email: verificationTargetEmail })
            })
            .then(response => {
                if (!response.ok) {
                    return response.json().then(err => { throw new Error(err.message || '验证码发送失败，请重试'); });
                }
                return response.json();
            })
            .then(data => {
                submitButton.innerHTML = originalButtonHTML;
                submitButton.disabled = false;

                // 2. 弹出输入框
                return Swal.fire({
                    title: '请输入邮箱验证码',
                    text: promptText,
                    input: 'text',
                    inputLabel: '验证码',
                    inputPlaceholder: '请输入6位验证码',
                    inputAttributes: { maxlength: 6 },
                    showCancelButton: true,
                    confirmButtonText: '确认并保存',
                    cancelButtonText: '取消',
                    preConfirm: (inputCode) => {
                        if (!/^\d{6}$/.test(inputCode)) {
                            Swal.showValidationMessage('请输入6位数字验证码');
                        }
                        return inputCode;
                    },
                    allowOutsideClick: () => false
                });
            })
            .then((result) => {
                // 3. 用户输入验证码后，提交表单
                if (result.isConfirmed && result.value) {
                    const code = result.value;
                    const hiddenInput = document.createElement('input');
                    hiddenInput.type = 'hidden';
                    hiddenInput.name = 'verification_code';
                    hiddenInput.value = code;
                    form.appendChild(hiddenInput);
                    form.submit();
                }
            })
            .catch(error => {
                Swal.fire({ icon: 'error', title: '操作失败', text: error.message });
                submitButton.innerHTML = originalButtonHTML;
                submitButton.disabled = false;
            });
        });
    }
});