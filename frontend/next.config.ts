import type {NextConfig} from 'next';
const config: NextConfig={output:'standalone',poweredByHeader:false,experimental:{cpus:1},
  async rewrites(){return [{source:'/api/:path*',destination:`${process.env.BACKEND_URL || 'http://api:8000'}/api/:path*`}];}};
export default config;
