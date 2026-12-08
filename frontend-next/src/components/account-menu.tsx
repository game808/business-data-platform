import {useEffect, useLayoutEffect, useRef, useState} from 'react'
import {createPortal} from 'react-dom'
import {Link} from '@tanstack/react-router'
import type {Account} from '../accounts'
import {usePeriod} from '../period'

type Props = {
  account: Account
  name?: string
  avatar?: string
  onProfile: () => void
  onLogout: () => void
  loggingOut?: boolean
  logoutError?: string
  /** sidebar：左下角头像；header：顶栏紧凑按钮，窄屏时侧栏可能被收起，仍要能退出 */
  variant: 'sidebar' | 'header'
}

const MENU_WIDTH = 200

/** 账号菜单：portal 渲染到 body，按触发按钮真实坐标定位，四边都夹在视口内。 */
export default function AccountMenu({account, name, avatar, onProfile, onLogout, loggingOut, logoutError, variant}: Props) {
  const [open, setOpen] = useState(false)
  const [position, setPosition] = useState<{left: number, top: number} | null>(null)
  const triggerRef = useRef<HTMLButtonElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const period = usePeriod()

  useLayoutEffect(() => {
    if (!open) return
    const rect = triggerRef.current?.getBoundingClientRect()
    if (!rect) return
    const spaceRight = window.innerWidth - rect.right - 16
    const left = spaceRight >= MENU_WIDTH ? rect.right + 10 : Math.max(12, rect.left - MENU_WIDTH - 10)
    // 底边与触发按钮对齐，向上展开；上方空间不足时改为向下
    const estimated = menuRef.current?.offsetHeight || 190
    const top = rect.bottom - estimated < 12 ? Math.min(window.innerHeight - estimated - 12, rect.bottom + 10) : rect.bottom - estimated
    setPosition({left: Math.min(left, window.innerWidth - MENU_WIDTH - 12), top: Math.max(12, top)})
  }, [open])

  useEffect(() => {
    if (!open) return
    const onPointer = (event: MouseEvent) => {
      const target = event.target as Node
      if (menuRef.current?.contains(target) || triggerRef.current?.contains(target)) return
      setOpen(false)
    }
    const onKey = (event: KeyboardEvent) => { if (event.key === 'Escape') setOpen(false) }
    const onViewport = () => setOpen(false)
    document.addEventListener('mousedown', onPointer)
    document.addEventListener('keydown', onKey)
    window.addEventListener('resize', onViewport)
    window.addEventListener('scroll', onViewport, true)
    return () => {
      document.removeEventListener('mousedown', onPointer)
      document.removeEventListener('keydown', onKey)
      window.removeEventListener('resize', onViewport)
      window.removeEventListener('scroll', onViewport, true)
    }
  }, [open])

  const compact = variant === 'header'
  return (
    <>
      <button ref={triggerRef} type="button" className={compact ? 'account-trigger account-trigger-compact' : 'sidebar-profile'}
        aria-label="账号与退出登录" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <span className="avatar">{avatar ? <img src={avatar} alt=""/> : name?.slice(0, 1) || '本'}</span>
        {!compact && <span className="sidebar-label">{name || '账号'}</span>}
      </button>
      {open && position && typeof document !== 'undefined' && createPortal(
        <div ref={menuRef} className="sidebar-account-menu" role="menu" aria-label="账号菜单"
          style={{position: 'fixed', left: position.left, top: position.top, zIndex: 900}}>
          <p className="sidebar-account-name">{name || account.username}
            <small>{account.role === 'admin' ? '管理员' : account.role === 'viewer' ? '只读' : '编辑'}</small>
          </p>
          {account.role === 'admin' && <button type="button" role="menuitem" className="sidebar-account-item"
            onClick={() => { setOpen(false); onProfile() }}>个人资料与外观</button>}
          <Link role="menuitem" className="sidebar-account-item" to="/account" search={period}
            onClick={() => setOpen(false)}>账号设置</Link>
          <button type="button" role="menuitem" className="sidebar-account-item sidebar-account-logout"
            disabled={loggingOut} onClick={onLogout}>{loggingOut ? '正在退出…' : '退出登录'}</button>
          {logoutError && <p className="sidebar-account-error" role="alert">{logoutError}</p>}
        </div>, document.body)}
    </>
  )
}
