import {NextRequest,NextResponse} from 'next/server';
export function proxy(request:NextRequest){
  const nonce=btoa(crypto.randomUUID());
  const policy=`default-src 'self'; script-src 'self' 'nonce-${nonce}'; style-src 'self' 'nonce-${nonce}'; img-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'`;
  const headers=new Headers(request.headers); headers.set('x-nonce',nonce); headers.set('Content-Security-Policy',policy);
  const response=NextResponse.next({request:{headers}});
  response.headers.set('Content-Security-Policy',policy); response.headers.set('Cache-Control','no-store');
  response.headers.set('X-Content-Type-Options','nosniff'); return response;
}
export const config={matcher:['/((?!api|_next/static|_next/image|favicon.ico).*)']};
