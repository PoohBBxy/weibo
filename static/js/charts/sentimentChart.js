import { animateValue } from '../utils/animations.js';

export async function renderSentimentChart() {
    const chartDom = document.getElementById('sentiment-pie-chart');
    // 如果页面上没有图表容器，则直接退出
    if (!chartDom) {
        return;
    }

    try {
        const response = await fetch('/page/api/sentiment_distribution');
        if (!response.ok) throw new Error(`HTTP error! status: ${response.status}`);

        const sentimentPayload = await response.json();
        const sentimentCounts = sentimentPayload.counts || {};
        const total = sentimentPayload.total || 0;

        const positiveCount = sentimentCounts.positive || 0;
        const negativeCount = sentimentCounts.negative || 0;
        const neutralCount = sentimentCounts.neutral || 0;

        // 获取用于显示统计数据的元素
        const positiveEl = document.getElementById('positive-stats');
        const negativeEl = document.getElementById('negative-stats');
        const neutralEl = document.getElementById('neutral-stats');

        // 确保所有元素都存在再执行DOM操作
        if (positiveEl && negativeEl && neutralEl) {
            // 先设置初始结构和百分比，数字部分用 <span> 包裹并设为 0
            positiveEl.innerHTML = `<span>0</span> (${total > 0 ? (positiveCount / total * 100).toFixed(1) : 0}%)`;
            negativeEl.innerHTML = `<span>0</span> (${total > 0 ? (negativeCount / total * 100).toFixed(1) : 0}%)`;
            neutralEl.innerHTML = `<span>0</span> (${total > 0 ? (neutralCount / total * 100).toFixed(1) : 0}%)`;

            // 对 <span> 元素调用动画函数，实现数字滚动效果
            animateValue(positiveEl.querySelector('span'), positiveCount);
            animateValue(negativeEl.querySelector('span'), negativeCount);
            animateValue(neutralEl.querySelector('span'), neutralCount);

        } else {
            // 如果找不到元素，在控制台给出清晰的错误提示
            console.error('错误: 找不到一个或多个情感统计元素 (#positive-stats, #negative-stats, #neutral-stats).');
        }

        const myChart = echarts.init(chartDom);
        const option = {
            title: {
                text: '总分析数', subtext: total.toLocaleString(), left: 'center', top: '40%',
                textStyle: { fontSize: 14, color: '#6c757d' },
                subtextStyle: { fontSize: 22, fontWeight: 'bold', color: '#343a40' }
            },
            tooltip: { trigger: 'item', formatter: '{b}: {c} ({d}%)' },
            legend: { show: false },
            series: [{
                name: '情感分布', type: 'pie', radius: ['60%', '80%'],
                avoidLabelOverlap: false, label: { show: false },
                labelLine: { show: false },
                data: [
                    { value: positiveCount, name: '正面' },
                    { value: negativeCount, name: '负面' },
                    { value: neutralCount, name: '中立' }
                ],
                color: ['#3cb72c', '#F42B3D', '#ffbb33']
            }]
        };
        myChart.setOption(option);
        window.addEventListener('resize', () => myChart.resize());

    } catch (error) {
        console.error('获取或渲染情感分析图表时发生严重错误:', error);
        if (chartDom) chartDom.innerHTML = "情感数据加载失败";
    }
}