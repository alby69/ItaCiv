const MIN_SCALE = 30;
const MAX_SCALE = 30000;
const VIEWPORT_PADDING = 40;

export class CanvasCamera {
  constructor(bounds) {
    this.bounds = bounds;
    this.width = 0;
    this.height = 0;
    this.scale = 1;
    this.fitScale = 0;
    this.offsetX = 0;
    this.offsetY = 0;
  }

  resize(width, height) {
    if (width <= 0 || height <= 0) return;
    const previousView = this.getViewState();
    this.width = width;
    this.height = height;
    this.fitScale = this.calculateFitScale();
    if (previousView) this.setViewState(previousView);
    else this.fit();
  }

  fit() {
    if (!this.width || !this.height) return;
    this.fitScale = this.calculateFitScale();
    this.scale = this.fitScale;
    const [topLeft, bottomRight] = this.bounds;
    this.offsetX = (this.width - this.scale * (topLeft[0] + bottomRight[0])) / 2;
    this.offsetY = (this.height - this.scale * (topLeft[1] + bottomRight[1])) / 2;
  }

  calculateFitScale() {
    const [topLeft, bottomRight] = this.bounds;
    const boundsWidth = bottomRight[0] - topLeft[0];
    const boundsHeight = bottomRight[1] - topLeft[1];
    return Math.max(
      1,
      Math.min(
        (this.width - VIEWPORT_PADDING) / boundsWidth,
        (this.height - VIEWPORT_PADDING) / boundsHeight,
      ),
    );
  }

  getViewState() {
    if (!this.width || !this.height || !this.fitScale) return null;
    return {
      centerX: (this.width / 2 - this.offsetX) / this.scale,
      centerY: (this.height / 2 - this.offsetY) / this.scale,
      zoom: this.scale / this.fitScale,
    };
  }

  setViewState({ centerX, centerY, zoom }) {
    if (
      !this.width
      || !this.height
      || !this.fitScale
      || !Number.isFinite(centerX)
      || !Number.isFinite(centerY)
      || !Number.isFinite(zoom)
      || zoom <= 0
    ) return false;
    this.scale = this.clampScale(this.fitScale * zoom);
    this.offsetX = this.width / 2 - centerX * this.scale;
    this.offsetY = this.height / 2 - centerY * this.scale;
    return true;
  }

  toScreen([x, y]) {
    return [this.offsetX + x * this.scale, this.offsetY + y * this.scale];
  }

  toWorld([x, y]) {
    return [(x - this.offsetX) / this.scale, (y - this.offsetY) / this.scale];
  }

  pan(deltaX, deltaY) {
    this.offsetX += deltaX;
    this.offsetY += deltaY;
  }

  zoomAt(screenX, screenY, factor) {
    if (!Number.isFinite(factor) || factor <= 0) return;
    const [worldX, worldY] = this.toWorld([screenX, screenY]);
    this.scale = this.clampScale(this.scale * factor);
    this.offsetX = screenX - worldX * this.scale;
    this.offsetY = screenY - worldY * this.scale;
  }

  zoomAround({ screenX, screenY, worldX, worldY, zoom }) {
    if (
      !this.fitScale
      || !Number.isFinite(screenX)
      || !Number.isFinite(screenY)
      || !Number.isFinite(worldX)
      || !Number.isFinite(worldY)
      || !Number.isFinite(zoom)
      || zoom <= 0
    ) return;
    this.scale = this.clampScale(this.fitScale * zoom);
    this.offsetX = screenX - worldX * this.scale;
    this.offsetY = screenY - worldY * this.scale;
  }

  clampScale(scale) {
    return Math.max(MIN_SCALE, Math.min(MAX_SCALE, scale));
  }
}
