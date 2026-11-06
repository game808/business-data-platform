import {it,expect} from 'vitest'
import {renderToStaticMarkup} from 'react-dom/server'
import {QueryClient,QueryClientProvider} from '@tanstack/react-query'
import {RefreshInfo,shortTimestamp} from './refresh-info'
it('uses actual source timestamps and scopes the metadata to the current business',()=>{const client=new QueryClient();for(const type of ['micro_topup','qinghai_topup'])client.setQueryData(['overview',type],{[type]:{businessType:type,daily:{latestPeriod:type==='micro_topup'?'2026-10-26':'2026-10-27'},syncUpdatedAt:'2026-10-26T03:12:09+08:00'}});const html=renderToStaticMarkup(<QueryClientProvider client={client}><RefreshInfo path="/micro"/></QueryClientProvider>);expect(html).toContain('2026-10-26');expect(html).toContain('同步 10-26 03:12');expect(html).not.toContain('2026-10-27')})
it('does not invent synchronization timestamps when unavailable',()=>{expect(shortTimestamp(undefined)).toBe('');expect(shortTimestamp('2026-10-26 03:12:09')).toBe('10-26 03:12')})

it('hides missing synchronization metadata while retaining the business date',()=>{const client=new QueryClient();client.setQueryData(['overview','micro_topup'],{micro_topup:{businessType:'micro_topup',daily:{latestPeriod:'2026-10-26'}}});const html=renderToStaticMarkup(<QueryClientProvider client={client}><RefreshInfo path="/micro"/></QueryClientProvider>);expect(html).toContain('最新业务日');expect(html).not.toContain('<small>');expect(html).not.toContain('未提供')})
