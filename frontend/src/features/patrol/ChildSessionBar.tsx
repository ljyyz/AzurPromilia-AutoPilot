import { useState } from 'react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Segmented } from '@/components/ui/segmented'
import { Tip } from '@/components/ui/tooltip'
import {
  useChildSessionConnect,
  useChildSessionDisconnect,
  useChildSessionLaunchGame,
  useChildSessionPending,
  useChildSessionPreview,
  useChildSessionRepair,
  useChildSessionSetMode,
  useChildSessionStatus,
} from '@/lib/queries'
import type { ChildSessionStatus } from '@/lib/types'

const transitionLabels: Partial<Record<ChildSessionStatus['state'], string>> = {
  connecting: '正在连接子会话…',
  launching_worker: '正在子会话启动后端引擎…',
  disconnecting: '正在断开子会话…',
}

export function useChildSessionBusy(status?: ChildSessionStatus) {
  const pending = useChildSessionPending()
  return pending || !!(status && transitionLabels[status.state])
}

export function ChildSessionMode({ status, disabled }: { status: ChildSessionStatus; disabled: boolean }) {
  const mode = useChildSessionSetMode()

  return (
    <div className="space-y-2">
      <Segmented
        aria-label="运行环境"
        value={status.mode}
        onValueChange={(value) => {
          if (value === 'local' || value === 'child') mode.mutate({ mode: value })
        }}
        options={[
          { value: 'local', label: '本机主桌面', disabled },
          { value: 'child', label: '后台子会话', disabled },
        ]}
      />
      {mode.error && <p role="alert" className="text-xs text-destructive">{mode.error.message}</p>}
    </div>
  )
}

export function ChildSessionControls({
  status,
  locked,
  busy,
}: {
  status: ChildSessionStatus
  locked: boolean
  busy: boolean
}) {
  const connect = useChildSessionConnect()
  const disconnect = useChildSessionDisconnect()
  const preview = useChildSessionPreview()
  const launchGame = useChildSessionLaunchGame()
  const [error, setError] = useState('')
  const callbacks = {
    onSuccess: () => setError(''),
    onError: (failure: Error) => setError(failure.message),
  }
  const transition = transitionLabels[status.state]
  const canConnect = status.state === 'disconnected' || status.state === 'error'
  const gamePath = status.config.game_exe_path.trim() || status.detected_game_path
  const disabled = busy || status.mode !== 'child'

  return (
    <div className="space-y-2">
      {!status.host_available && (
        <p className="break-words text-xs text-warning">缺少原生子会话宿主 native/apap_child_session_host.exe</p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        {transition && <Badge role="status" tone="warning" dot="pulse">{transition}</Badge>}
        {canConnect && (
          <>
            <span role="status" className={status.state === 'error' ? 'text-xs text-destructive' : 'text-xs text-muted-foreground'}>
              {status.state === 'error' ? status.last_error || '子会话启动失败' : '子会话未启动'}
            </span>
            <Button size="sm" disabled={disabled || locked || !status.host_available || status.env?.is_ready === false}
              onClick={() => connect.mutate({}, callbacks)}>
              启动子会话
            </Button>
          </>
        )}
        {status.state === 'ready' && (
          <>
            <Badge role="status" tone="success" dot>
              子会话{status.session_id != null && ` #${status.session_id}`} 就绪（{status.config.width}×{status.config.height}）
            </Badge>
            {status.preview_visible ? (
              <>
                <Button size="sm" variant="outline" disabled={disabled}
                  onClick={() => preview.mutate({ visible: false }, callbacks)}>
                  隐藏画面
                </Button>
                <Tip content={status.preview_read_only ? '当前为只读模式（已锁定键鼠，点击切换为可操作）' : '当前为可操作模式（点击锁定键鼠防误触）'}>
                  <Button size="sm" variant="outline" disabled={disabled}
                    onClick={() => preview.mutate({ visible: true, read_only: !status.preview_read_only }, callbacks)}>
                    {status.preview_read_only ? '允许操作' : '切回只读'}
                  </Button>
                </Tip>
              </>
            ) : (
              <>
                <Tip content="仅显示画面用于观看，锁定鼠标和键盘防止误点游戏">
                  <Button size="sm" variant="outline" disabled={disabled}
                    onClick={() => preview.mutate({ visible: true, read_only: true }, callbacks)}>
                    只读画面
                  </Button>
                </Tip>
                <Tip content="显示画面并允许用鼠标和键盘操作子会话">
                  <Button size="sm" variant="outline" disabled={disabled}
                    onClick={() => preview.mutate({ visible: true, read_only: false }, callbacks)}>
                    操作画面
                  </Button>
                </Tip>
              </>
            )}
            <Tip content={gamePath ? <span className="break-all">{gamePath}</span> : '请先配置游戏或启动器路径'}>
              <span className="inline-flex" tabIndex={!gamePath ? 0 : undefined}>
                <Button size="sm" variant="outline" disabled={disabled || !gamePath}
                  onClick={() => launchGame.mutate({}, callbacks)}>
                  开游戏
                </Button>
              </span>
            </Tip>
            <Button size="sm" variant="ghost" disabled={disabled || locked} onClick={() => disconnect.mutate({}, callbacks)}>
              断开
            </Button>
          </>
        )}
      </div>
      {canConnect && status.mode === 'child' && status.game_in_main_session && (
        <p className="text-xs text-warning">检测到主桌面正在运行游戏，建议先关闭后再在子会话启动</p>
      )}
      {error && error !== status.last_error && <p role="alert" className="text-xs text-destructive">{error}</p>}
    </div>
  )
}

export function ChildSessionBar({ locked }: { locked: boolean }) {
  const { data: status, isError } = useChildSessionStatus()
  const busy = useChildSessionBusy(status)
  const repair = useChildSessionRepair()
  if (!status || isError) return null

  return (
    <section aria-label="运行环境" className="mb-3 space-y-2 rounded-xl border bg-card p-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <span className="text-xs font-medium text-muted-foreground">运行环境</span>
        <ChildSessionMode status={status} disabled={locked || busy} />
      </div>
      {status.mode === 'child' && (
        <div className="space-y-2 border-t pt-2">
          {status.env && !status.env.is_ready && (
            <div className="flex flex-wrap items-center gap-2 text-xs text-warning">
              <span>子会话系统环境未就绪</span>
              <Button size="sm" variant="outline" disabled={locked || busy || !status.host_available}
                onClick={() => repair.mutate()}>
                一键修复
              </Button>
            </div>
          )}
          {repair.error && <p role="alert" className="text-xs text-destructive">{repair.error.message}</p>}
          <ChildSessionControls status={status} locked={locked} busy={busy} />
        </div>
      )}
    </section>
  )
}
