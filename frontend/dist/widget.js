/* Mağaza sitesine sohbet balonu ekler: <script src=".../widget.js" data-token="..." async></script> */
(function () {
  var s = document.currentScript, token = s && s.getAttribute('data-token');
  if (!token) return;
  var origin = new URL(s.src).origin;
  var btn = document.createElement('button'), frame = document.createElement('iframe');
  btn.setAttribute('aria-label', 'Destek sohbeti');
  btn.innerHTML = '<svg width="26" height="26" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/></svg>';
  btn.style.cssText = 'position:fixed;right:20px;bottom:20px;width:56px;height:56px;border-radius:50%;border:0;background:#35e0d0;color:#032220;cursor:pointer;box-shadow:0 4px 18px rgba(0,0,0,.35);z-index:2147483646;display:flex;align-items:center;justify-content:center';
  frame.title = 'Destek sohbeti';
  frame.src = origin + '/#/p/' + encodeURIComponent(token);
  frame.style.cssText = 'position:fixed;right:20px;bottom:88px;width:380px;max-width:calc(100vw - 40px);height:580px;max-height:calc(100vh - 110px);border:1px solid #1b3142;border-radius:16px;box-shadow:0 8px 32px rgba(0,0,0,.4);z-index:2147483646;display:none;background:#060d14';
  btn.onclick = function () { frame.style.display = frame.style.display === 'none' ? 'block' : 'none'; };
  document.body.appendChild(frame);
  document.body.appendChild(btn);
})();
