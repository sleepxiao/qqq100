// 数据通道配置
//
// mode = 'static'   读腾讯云 CloudBase 静态托管上的 JSON（当前生效）。
//                   数据由 CloudBase 云函数 qqq100Sync 每天 11:40 抓取并写入，
//                   不需要本机、不需要 GitHub Actions、不需要任何长期密钥。
//                   真机需要把 staticBase 的域名加进 request 合法域名。
// mode = 'cloudrun' 读微信云托管容器里的 nginx（备选）。云托管入口被第三方
//                   服务商授权占用，暂不可用；envId 填上后即可切换。
// mode = 'cloud'    读微信云开发文档型数据库（备选，当前环境只有 PostgreSQL，用不了）。
//
// cloudRun.envId 留空时，cloudrun 模式会自动回退到 static，不会白屏。
//
// 下面这些值都会随小程序代码一起发布，属于公开标识，不含任何密钥。
module.exports = {
  mode: 'static',

  // 主通道：腾讯云静态托管
  envId: 'civic-pigeon-d1gc0cqcudc2ccfe0',
  staticBase: 'https://civic-pigeon-d1gc0cqcudc2ccfe0-1532560557.tcloudbaseapp.com',

  // 备选通道：微信云托管（环境建好后把 envId 填进来，并把 mode 改成 'cloudrun'）
  cloudRun: {
    // 云托管控制台首页的环境 ID，形如 prod-1g2h3j4k
    envId: '',
    // 服务名，与 CI 里 wxcloud run:deploy --serviceName 保持一致
    service: 'nasdaq100',
  },

  // 数据每天北京时间 11:40 更新，这里只用于界面提示
  refreshHour: 11,
};
