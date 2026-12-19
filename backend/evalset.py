"""Doğruluk testi için 100 etiketli mesaj: kategori|aciliyet|mesaj"""

DATA = """
odeme|kritik|Kartımdan bilgim olmadan 8.000 TL çekilmiş!
odeme|kritik|Tek sipariş için üç kez ödeme alındı, hesabımda para kalmadı.
odeme|yuksek|Ödeme yaptım, para çekildi ama sipariş oluşmadı.
odeme|yuksek|Aynı sipariş iki kere ekstreme yansımış.
odeme|yuksek|İndirim kodum uygulanmadan tam fiyat çekildi, 900 TL fark var.
odeme|orta|Taksitli almıştım ama tek çekim görünüyor.
odeme|orta|Faturadaki tutar sepettekinden 40 TL fazla.
odeme|orta|Şirket adına fatura kesilmesi gerekiyordu, şahıs faturası gelmiş.
odeme|orta|Hediye çeki bakiyem ödemede görünmüyor.
odeme|dusuk|Hangi kartlara taksit yapıyorsunuz?
odeme|dusuk|Havale ile ödeme kabul ediyor musunuz?
odeme|dusuk|E-faturamı nereden indirebilirim?
odeme|dusuk|Kapıda ödeme seçeneği var mı?
odeme|kritik|Kart bilgilerim sitenizden çalınmış olabilir, şu an çekimler devam ediyor.
iade|yuksek|İade süremin son günü bugün ama iade butonu çalışmıyor.
iade|yuksek|Ürünü üç hafta önce geri gönderdim, 12.000 TL hâlâ yatmadı.
iade|yuksek|İadem depoya ulaşalı 15 gün oldu, ücret iadesi yok.
iade|orta|Gelen mont bir beden büyük, iade edip küçüğünü istiyorum.
iade|orta|İade kargo kodu bana ulaşmadı.
iade|orta|Siparişin yarısını iade ettim ama tamamı iade görünüyor.
iade|orta|Ürün fotoğraftaki renkte değil, geri göndermek istiyorum.
iade|orta|İade talebim 4 gündür onay bekliyor.
iade|dusuk|İade süresi kaç gün?
iade|dusuk|Kutusunu attım, yine de iade edebilir miyim?
iade|dusuk|İndirimli ürünlerde iade var mı?
iade|dusuk|İade kargosunu kim ödüyor?
iade|orta|Vazgeçtim, kulaklığı iade etmek istiyorum.
iade|dusuk|Hediye gelen ürünü ben iade edebilir miyim?
kargo|kritik|İnsülin soğutucum yarın sabaha kadar gelmezse ilaçlarım bozulacak, kargo kayıp.
kargo|yuksek|Teslim edildi yazıyor ama bana hiçbir paket gelmedi.
kargo|yuksek|Paketim parçalanmış geldi, 20.000 TL'lik televizyon kırık.
kargo|yuksek|Düğün cumartesi, gelinlik ayakkabım 10 gündür kargoda.
kargo|yuksek|Bana başkasının siparişi teslim edilmiş, benimki yok.
kargo|orta|Siparişim 8 gündür kargoya verilmedi.
kargo|orta|Takip numarası üç gündür aynı şubede görünüyor.
kargo|orta|İki ürün aldım, kutudan biri çıkmadı.
kargo|orta|Kurye evdeyken gelmedi ama adreste yoktu yazmış.
kargo|orta|Adresimi yanlış girmişim, kargo çıkmadan değiştirebilir miyiz?
kargo|dusuk|Kargo ücreti ne kadar?
kargo|dusuk|Kıbrıs'a gönderim yapıyor musunuz?
kargo|dusuk|Hangi kargo firmasıyla çalışıyorsunuz?
kargo|dusuk|Cumartesi teslimat oluyor mu?
teknik|kritik|Siteniz tamamen çökmüş, bayi olarak hiç sipariş giremiyoruz.
teknik|kritik|Sitede başka müşterilerin adres ve telefonlarını görebiliyorum.
teknik|yuksek|Ödeme sayfası herkeste 500 hatası veriyor.
teknik|yuksek|Aldığım laptop hiç açılmıyor, yarın sınavım var.
teknik|yuksek|Şarj aleti çok ısınıyor ve yanık kokusu geliyor.
teknik|orta|Uygulama güncellemeden sonra açılışta kapanıyor.
teknik|orta|Kulaklığın sol tarafından ses gelmiyor.
teknik|orta|Sepete ürün ekleyince sayfa donuyor.
teknik|orta|Akıllı saat telefonla eşleşmiyor.
teknik|orta|Bildirimler açık ama hiç bildirim gelmiyor.
teknik|dusuk|Uygulamada karanlık mod var mı?
teknik|dusuk|Yazıcının sürücüsünü nereden indiririm?
teknik|dusuk|Arama kutusunda fiyata göre sıralama olsa iyi olur.
teknik|dusuk|Saatin dilini nasıl Türkçe yaparım?
hesap|kritik|Hesabımı ele geçirmişler, adıma sipariş veriyorlar.
hesap|kritik|E-postam ve telefonum benden habersiz değiştirilmiş, giremiyorum.
hesap|yuksek|Hesabım sebepsiz kapatılmış, içinde 3.000 TL bakiyem var.
hesap|yuksek|Başka şehirden hesabıma giriş yapıldı diye uyarı geldi.
hesap|orta|Şifre sıfırlama maili gelmiyor.
hesap|orta|SMS doğrulama kodu ulaşmıyor.
hesap|orta|İki hesabım olmuş, birleştirebilir misiniz?
hesap|orta|Kayıtlı adresimi silemiyorum.
hesap|dusuk|Kullanıcı adımı nasıl değiştiririm?
hesap|dusuk|Bülten aboneliğinden çıkmak istiyorum.
hesap|dusuk|Profil fotoğrafı nereden ekleniyor?
hesap|dusuk|Doğum tarihimi yanlış girmişim.
hesap|orta|Hesabımı ve verilerimi tamamen silmenizi istiyorum.
hesap|dusuk|Üye olmadan alışveriş yapılabiliyor mu?
sikayet|kritik|Kuryeniz kapıda beni tehdit etti, adresimi biliyor, korkuyorum.
sikayet|kritik|Sattığınız ısıtıcı alev aldı, evde yangın çıkıyordu.
sikayet|yuksek|Müşteri temsilciniz telefonda bana hakaret etti.
sikayet|yuksek|Beşinci kez yazıyorum, kimse cevap vermiyor, tüketici hakem heyetine gideceğim.
sikayet|yuksek|Orijinal diye sattığınız parfüm sahte çıktı.
sikayet|orta|Reklamdaki hediye kutudan çıkmadı, bu yanıltıcı.
sikayet|orta|Çağrı merkezinde 45 dakika bekletildim.
sikayet|orta|Paketleme çok özensizdi.
sikayet|orta|Bir günde fiyatı iki katına çıkarıp indirim diye gösteriyorsunuz.
sikayet|dusuk|Çok fazla tanıtım SMS'i atıyorsunuz.
sikayet|dusuk|Site tasarımı çok karışık olmuş.
sikayet|dusuk|Eski paketleriniz daha çevreciydi.
sikayet|orta|Servis randevuma kimse gelmedi, bütün gün bekledim.
sikayet|dusuk|Ürün açıklamalarında yazım hataları var.
diger|dusuk|Destek ekibiniz çok hızlıydı, teşekkürler.
diger|dusuk|Mağazanız pazar günü açık mı?
diger|dusuk|Stajyer alıyor musunuz?
diger|dusuk|Bu telefon kılıfının mavisi ne zaman gelir?
diger|dusuk|Toplu alımda indirim yapıyor musunuz?
diger|dusuk|İzmir'de şubeniz var mı?
diger|dusuk|Bayilik şartlarınız nelerdir?
diger|orta|Gazeteciyim, yarınki haber için basın sorumlunuzla görüşmem gerek.
diger|orta|Okul projemiz için sponsorluk başvurusu yapmak istiyoruz, son gün cuma.
diger|dusuk|Kara cuma indirimleri ne zaman başlıyor?
diger|dusuk|Hediye paketi yapıyor musunuz?
diger|orta|Kurumsal 200 adet laptop için bu hafta teklif almamız lazım.
diger|dusuk|Instagram hesabınız hangisi?
diger|dusuk|Ürünleriniz nerede üretiliyor?
diger|dusuk|Fiziksel kataloğunuz var mı?
diger|dusuk|Engelli erişimine uygun mağazanız var mı?
"""


def load():
    return [tuple(line.split("|", 2)) for line in DATA.strip().splitlines()]
