var t = new URLSearchParams(location.search).get('t');
if (t) {
  var s = document.createElement('script');
  s.src = '/widget.js'; s.async = true; s.setAttribute('data-token', t);
  document.body.appendChild(s);
} else {
  document.getElementById('note').textContent = 'Adreste ?t=<portal kodu> yok. Paneldeki Siparişler > Mağaza entegrasyonu bölümünden "Örnek mağaza sayfasını aç" bağlantısını kullan.';
}
