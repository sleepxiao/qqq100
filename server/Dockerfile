# 微信云托管镜像
#
# 构建上下文是 server/ 目录，api/ 由 CI 从 public/api/ 复制进来
# （见 .github/workflows/sync-quota.yml 的「部署到微信云托管」步骤）。
# 数据直接打进镜像，容器启动即生效，不在运行时访问任何外部接口。

FROM nginx:1.27-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY api/ /usr/share/nginx/html/api/

EXPOSE 80
