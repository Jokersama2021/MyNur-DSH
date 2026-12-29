// SPDX-License-Identifier: Apache-2.0
// Only loaded by the optional local launcher. A fresh connection gets its own window.
(() => {
  // Use the game's existing pause action so it also releases the subscription
  // and invalidates late callbacks. Never toggle a paused game back on.
  function pauseGame() {
    const button = document.querySelector('#launch[data-testid="pause"], #go[data-testid="pause"]')
    button?.click()
  }

  document.addEventListener('DOMContentLoaded', () => {
    const help = document.getElementById('help')
    if (!help) return
    // Pause before the lighthouse records whether closing help should resume.
    help.addEventListener('click', pauseGame, true)
    document.querySelector('#manual ol li:last-child').textContent =
      '信号暂时中断时停止计分，恢复后重新预热。连接断开、查看说明或离开页面后，请按“继续领航”。'
  })

  window.MyNurLive = Object.freeze({
    subscribe(receive) {
      let closed = false
      let tick = 0
      let timer
      let stream

      function close() {
        if (closed) return
        closed = true
        clearTimeout(timer)
        stream?.close()
      }

      function lost() {
        if (closed) return
        close()
        // A dropout frame can recover. A closed EventSource needs a new start,
        // even if its final frame was already a dropout.
        pauseGame()
        document.getElementById('status').textContent = '连接已断开 · 点继续重连'
      }

      function watch(ms) {
        clearTimeout(timer)
        timer = setTimeout(lost, ms)
      }

      try {
        stream = new EventSource('./frames')
      } catch {
        // Let the start button finish its click before asking it to pause.
        watch(0)
        return close
      }
      stream.onerror = lost
      stream.onmessage = event => {
        if (closed) return
        let frame
        try { frame = JSON.parse(event.data) } catch { return lost() }
        if (frame?.tick !== tick + 1) return lost()
        tick = frame.tick
        watch(2200)
        receive(frame)
      }
      // Initial discovery, clock alignment and first full second.
      watch(7000)
      return close
    },
  })
})()
