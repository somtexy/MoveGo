/* MoveGo redesign v2 — reference structure transforms. Original icons kept. */
(function(){
var map={Ride:'ride.webp',Comfort:'comfort.webp',Keke:'keke.webp','One Click':'inhurry.webp',inHurry:'inhurry.webp',Couriers:'couriers.webp',Courier:'couriers.webp',Driver:'ride.webp'};
function base(){return /\/(passenger|driver)\//.test(location.pathname)?'../assets/icons/ride-categories/':'assets/icons/ride-categories/'}
function icon(name,cls){var i=document.createElement('img');i.src=base()+map[name];i.alt=name;i.className=cls||'mg-original-icon';return i}
/* enable Keke (reference: selectable) + original icons everywhere */
document.querySelectorAll('.movego-keke-soon,.movego-keke-disabled').forEach(function(b){
  b.disabled=false;b.removeAttribute('aria-disabled');b.removeAttribute('title');
  b.classList.remove('movego-keke-soon','movego-keke-disabled');b.dataset.service='Keke';b.setAttribute('aria-pressed','false');
});
document.querySelectorAll('[data-service]').forEach(function(b){
  var f=map[b.dataset.service];if(!f)return;
  var s=b.querySelector('svg');if(s)s.replaceWith(icon(b.dataset.service));
});
/* category order: Ride, Keke, Comfort, inHurry, Couriers */
['.categories','.service-options'].forEach(function(sel){
  var wrap=document.querySelector(sel);if(!wrap)return;
  var order=['Ride','Keke','Comfort','One Click','Couriers'];
  order.forEach(function(name){var el=wrap.querySelector('[data-service="'+name+'"]');if(el)wrap.appendChild(el)});
  wrap.querySelectorAll('[data-service]').forEach(function(b){
    b.addEventListener('click',function(){
      wrap.querySelectorAll('[data-service]').forEach(function(x){x.classList.remove('active','selected');x.setAttribute('aria-pressed','false')});
      b.classList.add(sel==='.categories'?'active':'selected');b.setAttribute('aria-pressed','true');
    });
  });
});
var page=location.pathname.split('/').pop();
/* ---------- HOME ---------- */
var dest=document.getElementById('destination-btn');
if(dest){
  var span=dest.querySelector('span');if(span)span.textContent='Where to & for how much?';
  var origin=document.querySelector('.origin-large');
  if(origin)origin.innerHTML='Set pickup point <span aria-hidden="true">›</span>';
  if(!document.querySelector('.mg-verified')){
    var v=document.createElement('div');v.className='mg-verified';
    v.appendChild(icon('Ride'));var t=document.createElement('span');
    t.textContent='All our drivers and vehicles are screened and verified';v.appendChild(t);
    document.querySelector('.bottom-sheet').before(v);
  }
  if(!document.querySelector('.mg-price-row')){
    var row=document.createElement('div');row.className='mg-price-row';
    row.innerHTML='<label><small>Your price</small><span class="mg-naira" aria-hidden="true">\u20a6</span><input id="mg-offer" inputmode="numeric" aria-label="Your price in naira" placeholder="2,500"></label><button class="primary" type="button" id="mg-offer-go">Find driver</button>';
    dest.after(row);
    var inp=row.querySelector('#mg-offer');inp.value=localStorage.getItem('movego_offer')||'';
    inp.addEventListener('input',function(){localStorage.setItem('movego_offer',inp.value)});
    row.querySelector('#mg-offer-go').addEventListener('click',function(){dest.click()});
  }
  if(!document.querySelector('.mg-saved')){
    var places=[];try{places=JSON.parse(localStorage.getItem('movego_saved_places')||'[]')}catch(e){}
    var names=places.map(function(p){return p.name||p.label||p.address}).filter(Boolean).slice(0,3);
    if(!names.length)names=['Transcorp Hilton Abuja','Wuse Market','Baze University'];
    var list=document.createElement('div');list.className='mg-saved';
    names.forEach(function(n){
      var b=document.createElement('button');b.type='button';
      b.innerHTML='<svg viewBox="0 0 24 24"><path d="M12 21s-7-5.5-7-11a7 7 0 0 1 14 0c0 5.5-7 11-7 11Z"/><circle cx="12" cy="10" r="2.6"/></svg>';
      var s=document.createElement('span');s.textContent=n;b.appendChild(s);
      b.addEventListener('click',function(){dest.click();var i=document.getElementById('destination-input');if(i){i.value=n;i.dispatchEvent(new Event('input',{bubbles:true}))}});
      list.appendChild(b);
    });
    document.querySelector('.mg-price-row').after(list);
  }
  var sp=document.querySelector('.search-panel h2');if(sp)sp.textContent='Enter your route';
  var di=document.getElementById('destination-input');if(di)di.placeholder='To';
}
/* ---------- DRAWER: exact reference menu ---------- */
var drawer=document.getElementById('drawer');
if(drawer){
  var rating=drawer.querySelector('.drawer-rating');
  if(rating)rating.innerHTML='<span class="stars">★★★★★</span> 5.00 (0)';
  var items={
    'City':['City rides','history.html','▦',1],'Request history':['Order history','history.html','◷'],
    'Couriers':['Couriers','destination.html','⬡'],'Notifications':['Notifications','notifications.html','♧'],
    'Safety':['Safety','safety.html','♢'],'Settings':['Settings','account.html','⚙'],
    'Support':['Support','help.html','▤']
  };
  var nav=drawer.querySelector('.menu-items');
  drawer.querySelectorAll('.menu-item').forEach(function(b){
    var key=b.dataset.demo||(b.dataset.notifications?'Notifications':b.dataset.account?'Settings':null);
    var cfg=items[key];
    if(!cfg){b.remove();return}
    b.querySelector('span:nth-child(2)').textContent=cfg[0];
    var ic=b.querySelector('.menu-icon');if(ic)ic.textContent=cfg[2];
    if(cfg[3])b.classList.add('mg-active');
    b.addEventListener('click',function(){location.href=cfg[1]});
  });
  ['City','Request history','Couriers','Notifications','Safety','Settings','Support'].forEach(function(k){
    var b=[].find.call(drawer.querySelectorAll('.menu-item'),function(x){
      return (x.dataset.demo||(x.dataset.notifications?'Notifications':x.dataset.account?'Settings':''))===k});
    if(b&&nav)nav.appendChild(b);
  });
  var social=drawer.querySelector('.drawer-social');
  if(social)social.innerHTML='<span>f</span><span>◎</span>';
  var head=drawer.querySelector('.drawer-head');
  if(head&&!head.querySelector('.mg-profile-chev')){
    var c=document.createElement('span');c.className='mg-profile-chev';c.textContent='›';
    c.style.cssText='margin-left:auto;font-size:24px;color:#cfcfcf';head.appendChild(c);
    head.style.cursor='pointer';head.addEventListener('click',function(){location.href='account.html'});
  }
}
/* ---------- DESTINATION: Enter your route ---------- */
if(page==='destination.html'){
  var h=document.querySelector('.top h1');if(h)h.textContent='Enter your route';
  document.querySelectorAll('.content>.eyebrow,.content>h2,.content>.subhead').forEach(function(e){e.remove()});
  var pk=document.getElementById('pickup'),dr=document.getElementById('dropoff');
  if(pk)pk.placeholder='From';if(dr)dr.placeholder='To';
}
/* ---------- HISTORY / SUPPORT titles ---------- */
if(page==='history.html'){var hh=document.querySelector('.top h1');if(hh)hh.textContent='Order history';
  var intro=document.querySelector('.intro');if(intro)intro.remove();}
if(page==='help.html'){var ht=document.querySelector('.top strong');if(ht)ht.textContent='Support';
  var hero=document.querySelector('section.hero');if(hero)hero.remove();}
/* ---------- SAFETY: reference top + protected grid ---------- */
if(page==='safety.html'&&!document.querySelector('.mg-safety-top')){
  var title=document.querySelector('.top .heading strong');if(title)title.textContent='Safety';
  var sub=document.querySelector('.top .heading small');if(sub)sub.remove();
  var shero=document.querySelector('section.hero');if(shero)shero.remove();
  var top=document.createElement('div');top.className='mg-safety-top';
  top.innerHTML='<a href="help.html"><svg viewBox="0 0 24 24"><path d="M21 12a8 8 0 0 1-8 8H4l2-3a8 8 0 1 1 15-5Z"/></svg>Support</a>'+
    '<a href="#trusted-contact"><svg viewBox="0 0 24 24"><circle cx="9" cy="8" r="3.5"/><path d="M3 20c0-3.3 2.7-5.5 6-5.5s6 2.2 6 5.5M16 5a3.5 3.5 0 0 1 0 7M21 20c0-2.8-1.8-4.8-4.5-5.3"/></svg>Emergency contacts</a>';
  var call=document.createElement('a');call.className='mg-call112';call.href='tel:112';call.textContent='🔔 Call 112';
  var head2=document.createElement('h2');head2.className='mg-protected';head2.textContent="How you're protected";
  var grid=document.createElement('div');grid.className='mg-protect-grid';
  [['Proactive safety support','🛡️'],['Drivers verification','🪪'],['Protecting your privacy','📞'],
   ['Staying safe on every ride','🦺'],['Accidents: Steps to take','⚠️']].forEach(function(x){
    var a=document.createElement('article');a.innerHTML='<h3></h3><span class="mg-sticker"></span>';
    a.querySelector('h3').textContent=x[0];a.querySelector('.mg-sticker').textContent=x[1];grid.appendChild(a);
  });
  var header=document.querySelector('header.top');
  [grid,head2,call,top].forEach(function(el){header.after(el)});
  var contacts=document.querySelector('.contacts');if(contacts)contacts.id='trusted-contact';
}
/* ---------- SETTINGS: income card + city + logout ---------- */
if(page==='account.html'&&!document.querySelector('.mg-income')){
  var at=document.querySelector('.top strong');if(at)at.textContent='Settings';
  var inc=document.createElement('section');inc.className='mg-income';
  inc.innerHTML='<h2>How do you want to get income with us?</h2>';
  [['Ride','City driver','Drive passengers around the city','../driver/setup.html'],
   ['Couriers','Courier','Deliver packages up to 20kg within the city','../driver/setup.html']].forEach(function(x){
    var b=document.createElement('button');b.type='button';b.className='mg-income-row';
    var tile=document.createElement('span');tile.className='tile';tile.appendChild(icon(x[0]));b.appendChild(tile);
    var mid=document.createElement('span');mid.innerHTML='<strong></strong><small></small>';
    mid.querySelector('strong').textContent=x[1];mid.querySelector('small').textContent=x[2];b.appendChild(mid);
    var ch=document.createElement('span');ch.className='chev';ch.textContent='›';b.appendChild(ch);
    b.addEventListener('click',function(){location.href=x[3]});inc.appendChild(b);
  });
  var identity=document.querySelector('.identity');identity.after(inc);
  var city=document.createElement('div');city.className='mg-city';
  city.innerHTML='<div><strong>Abuja</strong><small>Change the city</small></div><span class="pin">⌖</span>';
  inc.after(city);
}
/* ---------- ROLE: driver onboarding reference ---------- */
if(page==='role.html'&&!document.querySelector('.mg-get-income')){
  var intro2=document.querySelector('.intro');if(intro2)intro2.remove();
  var green=document.createElement('section');green.className='mg-get-income';
  green.innerHTML='<h2>Get income with us</h2><ul><li>◷&ensp;Flexible hours</li><li>▤&ensp;Your prices</li><li>%&ensp;Low service payments</li></ul>';
  var opts=document.querySelector('.options');opts.before(green);
  document.querySelectorAll('.role-card').forEach(function(card){
    var isDriver=card.dataset.role==='driver';
    var ri=card.querySelector('.role-icon');
    if(ri){ri.innerHTML='';ri.appendChild(icon(isDriver?'Ride':'Couriers'))}
    var strong=card.querySelector('.role-copy strong');
    var small=card.querySelector('.role-copy small');
    if(strong)strong.textContent=isDriver?'Driver':'Courier';
    if(small)small.textContent=isDriver?'Drive passengers around the city':'Deliver packages up to 20kg within the city';
    var chev=card.querySelector('.chevron');if(chev)chev.remove();
  });
  var drv=document.querySelector('.role-card[data-role="driver"]');if(drv)opts.prepend(drv);
  var have=document.createElement('a');have.className='mg-have-account';have.href='home.html';have.textContent='I already have an account';
  var pass=document.createElement('a');pass.className='mg-passenger-mode';pass.href='home.html';pass.textContent='Go to passenger mode';
  opts.after(pass);opts.after(have);
}
/* ---------- DRIVER SETUP: personal information ---------- */
if(page==='setup.html'&&!document.querySelector('.mg-progress')){
  var dh=document.querySelector('.intro h1');if(dh)dh.textContent='Personal information';
  var de=document.querySelector('.intro .eyebrow');if(de)de.remove();
  var form=document.getElementById('driver-form');
  if(form){
    var tile=document.createElement('div');tile.className='mg-photo-tile';tile.textContent='+';
    var cap=document.createElement('small');cap.textContent='Profile photo';
    form.prepend(cap);form.prepend(tile);
    var submit=document.getElementById('submit');
    var prog=document.createElement('div');prog.className='mg-progress';
    prog.innerHTML='<strong>1 of 3</strong><span class="bar"><i></i></span>';
    if(submit){submit.textContent='Next ›';submit.classList.add('next');prog.appendChild(submit)}
    form.after(prog);
  }
  var topbar=document.querySelector('header.top');
  if(topbar&&!topbar.querySelector('.mg-help-link')){
    var help=document.createElement('a');help.className='mg-help-link';help.href='../passenger/help.html';help.textContent='Help';
    help.style.marginLeft='auto';topbar.appendChild(help);
  }
}
})();
