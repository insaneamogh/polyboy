import { useEffect, useRef } from 'react'
import { useBotStore } from '../store/botStore'
import type { WsMessage, PortfolioData, Position, Signal, RiskSummary, StrategyStatus } from '../types'

const WS_URL = `ws://${window.location.host}/ws`
const RECONNECT_DELAY_MS = 3000

export function useWebSocket() {
  const wsRef = useRef<WebSocket | null>(null)
  const { setPortfolio, setPositions, setSignals, setRisk, setStrategies, setConnected } = useBotStore()

  useEffect(() => {
    let reconnectTimeout: ReturnType<typeof setTimeout>
    let unmounted = false

    function connect() {
      if (unmounted) return
      const ws = new WebSocket(WS_URL)
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
      }

      ws.onmessage = (event) => {
        try {
          const msg: WsMessage = JSON.parse(event.data)
          switch (msg.type) {
            case 'portfolio':
              setPortfolio(msg.payload as PortfolioData)
              break
            case 'positions':
              setPositions(msg.payload as Position[])
              break
            case 'signals':
              setSignals(msg.payload as Signal[])
              break
            case 'risk':
              setRisk(msg.payload as RiskSummary)
              break
            case 'strategies':
              setStrategies(msg.payload as StrategyStatus[])
              break
            case 'heartbeat':
              // keep-alive, no state update needed
              break
          }
        } catch {
          // ignore parse errors
        }
      }

      ws.onclose = () => {
        setConnected(false)
        wsRef.current = null
        if (!unmounted) {
          reconnectTimeout = setTimeout(connect, RECONNECT_DELAY_MS)
        }
      }

      ws.onerror = () => {
        ws.close()
      }
    }

    connect()

    return () => {
      unmounted = true
      clearTimeout(reconnectTimeout)
      wsRef.current?.close()
    }
  }, [setPortfolio, setPositions, setSignals, setRisk, setStrategies, setConnected])
}
