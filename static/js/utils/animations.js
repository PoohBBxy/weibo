/**
 * 数字滚动动画函数 (缓动效果)
 * @param {HTMLElement} element - 需要动画的DOM元素
 * @param {number} endValue - 最终的目标数值
 * @param {number} duration - 动画持续时间（毫秒）
 */
export function animateValue(element, endValue, duration = 1500) {
    if (!element) return;
    if (isNaN(endValue)) {
        element.innerText = endValue;
        return;
    }
    const startValue = parseInt(element.innerText.replace(/,/g, '')) || 0;
    const range = endValue - startValue;
    let startTime = null;
    const easeOutQuad = t => t * (2 - t);

    function step(timestamp) {
        if (!startTime) startTime = timestamp;
        const progress = timestamp - startTime;
        const percentage = Math.min(progress / duration, 1);
        const easedPercentage = easeOutQuad(percentage);
        const currentValue = Math.floor(easedPercentage * range + startValue);
        element.innerText = currentValue.toLocaleString();

        if (percentage < 1) {
            requestAnimationFrame(step);
        } else {
            element.innerText = endValue.toLocaleString();
        }
    }
    requestAnimationFrame(step);
}

/**
 * 初始化所有带 .count-up 类的元素的动画
 */
export function initCountUpAnimations() {
    const elements = document.querySelectorAll('.count-up');
    elements.forEach(el => {
        const targetValue = parseFloat(el.getAttribute('data-target-value'));
        if (!isNaN(targetValue)) {
            animateValue(el, targetValue);
        }
    });
}