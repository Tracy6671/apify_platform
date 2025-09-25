/**
 * 方格粒子动画类
 */
class GridParticleAnimation {
  constructor(canvasId, options = {}) {
    // 获取canvas元素
    this.canvas = document.getElementById(canvasId);
    if (!this.canvas) {
      console.error(`Canvas元素${canvasId}未找到`);
      return;
    }

    // 获取绘图上下文
    this.ctx = this.canvas.getContext('2d');

    // 设置默认配置 - 专注于方格粒子效果
    this.config = {
      particleCount: options.particleCount || 200,   // 粒子数量
      gridSize: options.gridSize || 4,               // 方格大小
      particleSpeed: options.particleSpeed || 0.5,   // 粒子移动速度
      backgroundColor: options.backgroundColor || '#121212' // 背景颜色
    };

    // 存储粒子数组
    this.particles = [];

    // 初始化
    this.init();
  }

  /**
   * 初始化canvas和粒子系统
   */
  init() {
    // 设置canvas尺寸为窗口大小
    this.resizeCanvas();

    // 创建方格粒子
    this.createGridParticles();

    // 开始动画
    this.animate();
  }

  /**
   * 调整canvas尺寸
   */
  resizeCanvas() {
    this.canvas.width = window.innerWidth;
    this.canvas.height = window.innerHeight;

    // 监听窗口大小变化
    window.addEventListener('resize', () => {
      this.canvas.width = window.innerWidth;
      this.canvas.height = window.innerHeight;
    });
  }

  /**
   * 创建方格粒子，带有绿色和灰色渐变效果
   */
  createGridParticles() {
    this.particles = [];

    for (let i = 0; i < this.config.particleCount; i++) {
      // 随机生成粒子属性
      const gridSize = this.config.gridSize;
      const x = Math.random() * (this.canvas.width - gridSize) + gridSize / 2;
      const y = Math.random() * (this.canvas.height - gridSize) + gridSize / 2;

      // 随机移动方向
      const directionX = (Math.random() - 0.5) * this.config.particleSpeed;
      const directionY = (Math.random() - 0.5) * this.config.particleSpeed;

      // 随机生成绿色到灰色的渐变颜色
      // 根据位置决定颜色倾向：中心区域更绿，边缘区域更灰
      const centerDist = Math.sqrt(
        Math.pow(x - this.canvas.width / 2, 2) +
        Math.pow(y - this.canvas.height / 2, 2)
      );
      const maxDist = Math.sqrt(
        Math.pow(this.canvas.width / 2, 2) +
        Math.pow(this.canvas.height / 2, 2)
      );
      const greenFactor = 1 - (centerDist / maxDist);

      // 生成绿色系颜色
      const greenBase = Math.floor(100 + greenFactor * 155); // 100-255
      const grayBase = Math.floor(30 + Math.random() * 50);  // 30-80

      // 随机决定是绿色还是灰色粒子
      const isGreen = Math.random() < 0.7 + (greenFactor * 0.2); // 中心区域更多绿色
      const color = isGreen
        ? `rgb(${Math.floor(greenBase * 0.7)}, ${greenBase}, ${Math.floor(greenBase * 0.3)})`
        : `rgb(${grayBase}, ${grayBase}, ${grayBase})`;

      // 添加粒子到数组
      this.particles.push({
        x,
        y,
        size: gridSize,
        directionX,
        directionY,
        color
      });
    }
  }

  /**
   * 绘制所有方格粒子
   */
  drawGridParticles() {
    this.particles.forEach(particle => {
      // 绘制方格粒子
      this.ctx.fillStyle = particle.color;
      this.ctx.fillRect(
        particle.x - particle.size / 2,
        particle.y - particle.size / 2,
        particle.size,
        particle.size
      );
    });
  }

  /**
   * 更新所有粒子的位置
   */
  updateParticles() {
    this.particles.forEach(particle => {
      // 更新粒子位置
      particle.x += particle.directionX;
      particle.y += particle.directionY;

      // 边界碰撞检测 - 让粒子在画布范围内反弹
      if (particle.x < particle.size / 2 || particle.x > this.canvas.width - particle.size / 2) {
        particle.directionX = -particle.directionX;
      }
      if (particle.y < particle.size / 2 || particle.y > this.canvas.height - particle.size / 2) {
        particle.directionY = -particle.directionY;
      }
    });
  }

  /**
   * 动画循环 - 只保留核心的粒子动画
   */
  animate() {
    // 清空画布
    this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);

    // 设置背景色
    this.ctx.fillStyle = this.config.backgroundColor;
    this.ctx.fillRect(0, 0, this.canvas.width, this.canvas.height);

    // 更新粒子位置
    this.updateParticles();

    // 绘制方格粒子
    this.drawGridParticles();

    // 请求下一帧动画
    requestAnimationFrame(() => this.animate());
  }
}

/**
 * DOM加载完成后初始化动画
 */
document.addEventListener('DOMContentLoaded', () => {
  // 创建canvas元素（如果不存在）
  function createCanvasElement() {
    if (!document.getElementById('gridParticleCanvas')) {
      const canvas = document.createElement('canvas');
      canvas.id = 'gridParticleCanvas';
      canvas.style.position = 'fixed';
      canvas.style.top = '0';
      canvas.style.left = '0';
      canvas.style.zIndex = '-1'; // 置于底层
      document.body.appendChild(canvas);
    }
  }

  // 创建canvas元素
  createCanvasElement();

  // 初始化方格粒子动画
  const animation = new GridParticleAnimation('gridParticleCanvas', {
    particleCount: 250,    // 粒子数量
    gridSize: 4,           // 方格大小
    particleSpeed: 0.4,    // 移动速度
    backgroundColor: '#000000' // 深灰色背景
  });
});