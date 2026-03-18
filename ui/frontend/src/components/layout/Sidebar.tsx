import { NavLink } from 'react-router-dom'
import {
  LayoutDashboard,
  TrendingUp,
  Zap,
  History,
  Settings2,
} from 'lucide-react'
import { useBotStore } from '../../store/botStore'

const links = [
  { to: '/',          icon: LayoutDashboard, label: 'Dashboard'  },
  { to: '/positions', icon: TrendingUp,       label: 'Positions'  },
  { to: '/signals',   icon: Zap,              label: 'Signals'    },
  { to: '/trades',    icon: History,          label: 'Trades'     },
  { to: '/controls',  icon: Settings2,        label: 'Controls'   },
]

export function Sidebar() {
  const connected = useBotStore((s) => s.connected)

  return (
    <aside className="w-56 shrink-0 bg-zinc-950 border-r border-zinc-800 flex flex-col h-full">
      {/* Logo */}
      <div className="px-4 py-5 border-b border-zinc-800">
        <div className="flex items-center gap-2">
          <span className="text-emerald-400 font-mono font-bold text-lg">POLY</span>
          <span className="text-zinc-400 font-mono font-bold text-lg">BOT</span>
        </div>
        <div className="mt-1 flex items-center gap-1.5">
          <span className={`w-1.5 h-1.5 rounded-full ${connected ? 'bg-emerald-400 animate-pulse' : 'bg-red-400'}`} />
          <span className="text-xs text-zinc-500 font-mono">
            {connected ? 'CONNECTED' : 'DISCONNECTED'}
          </span>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex-1 px-2 py-4 space-y-1">
        {links.map(({ to, icon: Icon, label }) => (
          <NavLink
            key={to}
            to={to}
            end={to === '/'}
            className={({ isActive }) =>
              `flex items-center gap-3 px-3 py-2 rounded-md text-sm font-mono transition-colors ${
                isActive
                  ? 'bg-emerald-500/15 text-emerald-400 border border-emerald-500/20'
                  : 'text-zinc-400 hover:text-zinc-100 hover:bg-zinc-800'
              }`
            }
          >
            <Icon size={16} />
            {label}
          </NavLink>
        ))}
      </nav>

      {/* Footer */}
      <div className="px-4 py-3 border-t border-zinc-800">
        <p className="text-xs text-zinc-600 font-mono">v1.0.0 · paper mode</p>
      </div>
    </aside>
  )
}
