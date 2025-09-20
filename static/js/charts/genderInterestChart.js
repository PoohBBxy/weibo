export async function loadGenderInterestChart() {
    try {
        const res = await fetch('/page/api/gender_interest_data');
        const data = await res.json();
        const maleData = data.male || [];
        const femaleData = data.female || [];
        const categories = maleData.map(d => d.name);
        const maleValues = maleData.map(d => d.value);
        const femaleValues = femaleData.map(d => d.value);

        const chartDom = document.getElementById('gender-interest-chart');
        if (!chartDom) return;
        if (window.genderInterestChartInstance) {
            window.genderInterestChartInstance.dispose();
        }
        const myChart = echarts.init(chartDom);
        window.genderInterestChartInstance = myChart;

        // 根据当前主题动态确定颜色
        const bodyStyles = getComputedStyle(document.body);
        const bodyColor = bodyStyles.color;
        const isDarkMode = document.body.classList.contains('dark');

        const tooltipBgColor = isDarkMode ? 'rgba(25, 25, 25, 0.9)' : 'rgba(255, 255, 255, 0.95)';
        const splitLineColor = isDarkMode ? 'rgba(255, 255, 255, 0.1)' : 'rgba(0, 0, 0, 0.08)';
        const borderColor = isDarkMode ? '#424242' : '#ddd';

        const option = {
            backgroundColor: 'transparent',
            tooltip: {
                trigger: 'axis', axisPointer: { type: 'shadow' },
                backgroundColor: tooltipBgColor,
                borderColor: borderColor,
                borderWidth: 1,
                textStyle: { color: bodyColor },
                formatter: params => {
                    const category = params[0]?.axisValue;
                    const index = params[0].dataIndex;
                    const total = maleValues[index] + femaleValues[index];
                    let result = `<strong>${category}</strong><br/>`;
                    result += params.map(p => {
                        const percentage = total > 0 ? (p.value / total * 100).toFixed(1) : 0;
                        return `${p.marker}${p.seriesName}: ${p.value} (${percentage}%)`;
                    }).join('<br/>');
                    return result;
                }
            },
            legend: { data: ['男性', '女性'], top: 0, textStyle: { color: bodyColor } },
            grid: { left: '5%', right: '5%', bottom: '15%', top: '20%', containLabel: true },
            xAxis: { type: 'category', data: categories, axisLabel: { rotate: 45, interval: 0, color: bodyColor }, axisLine: { lineStyle: { color: bodyColor } } },
            yAxis: { type: 'value', show: true, axisLabel: { color: bodyColor }, axisLine: { lineStyle: { color: bodyColor } }, splitLine: { lineStyle: { color: splitLineColor } } },
            series: [
                { name: '男性', type: 'bar', data: maleValues, itemStyle: { color: '#4A90E2' }, emphasis: { itemStyle: { color: '#3A80D2' } }, barWidth: '30%' },
                { name: '女性', type: 'bar', data: femaleValues, itemStyle: { color: '#E94E77' }, emphasis: { itemStyle: { color: '#D93E67' } }, barWidth: '30%' }
            ],
            animation: true, animationDuration: 1000
        };
        myChart.setOption(option);
        window.addEventListener('resize', () => myChart.resize());
    } catch (error) {
        console.error('加载性别兴趣数据失败:', error);
        const chartDom = document.getElementById('gender-interest-chart');
        if (chartDom) chartDom.innerHTML = '<div style="color: red; padding: 20px;">数据加载失败</div>';
    }
}
