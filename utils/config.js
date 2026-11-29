// 数据通道配置
//
// mode = 'cloudrun' 读微信云托管（当前目标）：容器内 nginx 吐 JSON，
//                   小程序通过 wx.cloud.callContainer 访问，不需要域名白名单、不需要备案
// mode = 'static'   读腾讯云静态托管上的 JSON，需要把域名加进 request 合法域名
// mode = 'cloud'    读微信云开发文档型数据库，需要环境已绑定小程序
//
// cloudRun.envId 留空时，cloudrun 模式会自动回退到 static，不会白屏。
//
// 下面这些值都会随小程序代码一起发布，属于公开标识，不含任何密钥。
module.exports = {
  mode: 'cloudrun',

  cloudRun: {
    // 云托管控制台首页的环境 ID，形如 prod-1g2h3j4k
    envId: '',
    // 服务名，与 CI 里 wxcloud run:deploy --serviceName 保持一致
    service: 'nasdaq100',
  },

  // 静态托管兜底通道（云托管不可用时使用）
  envId: 'civic-pigeon-d1gc0cqcudc2ccfe0',
  staticBase: 'https://civic-pigeon-d1gc0cqcudc2ccfe0-1532560557.tcloudbaseapp.com',

  // 数据每天由 GitHub Actions 在北京时间 11:40 抓取并部署，这里只用于界面提示
  refreshHour: 11,
};
