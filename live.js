// SPDX-License-Identifier: Apache-2.0
// Only loaded by the optional local launcher. A fresh connection gets its own window.
(() => {
  window.MyNurLive = Object.freeze({
    subscribe(receive) {
      let closed = false
      let tick = 0
      let lastState
      let timer
      const stream = new EventSource('./frames')

      function close() {
        closed = true
        clearTimeout(timer)
        stream.close()
      }

      function lost() {
        if (closed) return
        close()
        if (lastState !== 'dropout') {
          receive({tick: tick + 1, state: 'dropout', valid: 0, score: null})
        }
      }

      function watch(ms) {
        clearTimeout(timer)
        timer = setTimeout(lost, ms)
      }

      stream.onerror = lost
      stream.onmessage = event => {
        if (closed) return
        let frame
        try { frame = JSON.parse(event.data) } catch { return lost() }
        if (frame.tick !== tick + 1) return lost()
        tick = frame.tick
        lastState = frame.state
        watch(2200)
        receive(frame)
      }
      // Initial discovery, clock alignment and first full second.
      watch(7000)
      return close
    },
  })
})()
