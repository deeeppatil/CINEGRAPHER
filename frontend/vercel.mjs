// The browser uses its own origin for both session cookies and API requests.
const api = process.env.API_ORIGIN
if (!api || !api.startsWith('https://') || new URL(api).origin !== api) {
  throw new Error('Set API_ORIGIN to the Render HTTPS origin without a trailing slash.')
}

export const config = {
  framework: 'vite',
  buildCommand: 'npm run build',
  outputDirectory: 'dist',
  rewrites: [
    { source: '/api/:path*/', destination: api + '/api/:path*/' },
    { source: '/api/:path*', destination: api + '/api/:path*' },
    { source: '/(.*)', destination: '/index.html' },
  ],
  headers: [
    {
      source: '/(.*)',
      headers: [
        { key: 'X-Content-Type-Options', value: 'nosniff' },
        { key: 'X-Frame-Options', value: 'DENY' },
        { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
        { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
      ],
    },
    {
      source: '/api/:path*',
      headers: [{ key: 'Cache-Control', value: 'private, no-store' }],
    },
  ],
}
