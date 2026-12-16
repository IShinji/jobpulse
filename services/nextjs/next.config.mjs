/** @type {import('next').NextConfig} */
export default {
  // 构建产物放 dist：基线 eslint.config.js 已忽略 dist（不改基线副本，也不 lint 生成代码）
  distDir: "dist",
  // 镜像构建时设 NEXT_OUTPUT=standalone；本机 next start / 测试不受影响
  ...(process.env.NEXT_OUTPUT ? { output: process.env.NEXT_OUTPUT } : {}),
  poweredByHeader: false,
  allowedDevOrigins: ["127.0.0.1"],
};
