import "@testing-library/jest-dom/vitest";

// jsdom does not implement scrollIntoView by default
if (!Element.prototype.scrollIntoView) {
  Element.prototype.scrollIntoView = () => {};
}
