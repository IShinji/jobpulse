/** @type {import('next').NextConfig} */
export default {
  // 构建产物放 dist：基线 eslint.config.js 已忽略 dist（不改基线副本，也不 lint 生成代码）
  distDir: "dist",
  poweredByHeader: false,
  allowedDevOrigins: ["127.0.0.1"],
};
