/* ==========================================================================
   知涧 Zhijian — Neo-Pop 3D Studio Engine (Vanilla JS · Zero Dependencies)
   - True multi-layer 3D card tilt + specular light sweep
   - Full-screen kinetic curtain reader for 1300-word breakdowns & AI analysis
   - Reading feedback + spring WORTH ✓ stamp sync
   - Upwork quick-fill keyword stickers & on-demand DeepSeek Flash scanner
   - Layout view toggle (海报网格 / 列表) + keyboard j/k/o/slash navigation
   ========================================================================== */

(() => {
  'use strict';

  /* 0. Multi-Theme Picker (Light + 5 Cohesive Dark Palettes) */
  const THEME_KEY = 'zhijian-theme';
  const rootEl = document.documentElement;
  const themeMeta = document.querySelector('meta[name="theme-color"]');
  const THEME_META = {
    light: { label: '浅色', color: '#f4f4f1' },
    'dark-amber': { label: '暖炭琥珀', color: '#141210' },
    'dark-coral': { label: '暗夜珊瑚', color: '#0d0d10' },
    'dark-indigo': { label: '深邃靛蓝', color: '#0a0b10' },
    'dark-emerald': { label: '石墨翡翠', color: '#101214' },
    'dark-mono': { label: '纯净黑白', color: '#0a0a0a' },
  };

  function applyTheme(name) {
    const key = THEME_META[name] ? name : 'light';
    if (key === 'light') {
      rootEl.removeAttribute('data-theme');
    } else {
      rootEl.setAttribute('data-theme', key);
    }
    if (themeMeta) themeMeta.setAttribute('content', THEME_META[key].color);
    document.querySelectorAll('[data-theme-label]').forEach((el) => {
      el.textContent = THEME_META[key].label;
    });
    document.querySelectorAll('[data-set-theme]').forEach((btn) => {
      btn.classList.toggle('active', btn.dataset.setTheme === key);
    });
  }

  applyTheme(rootEl.getAttribute('data-theme') || 'light');

  document.addEventListener('click', (event) => {
    const opt = event.target.closest('[data-set-theme]');
    if (opt) {
      const next = opt.dataset.setTheme;
      applyTheme(next);
      try { localStorage.setItem(THEME_KEY, next); } catch {}
      const picker = opt.closest('details.theme-picker');
      if (picker) picker.open = false;
      return;
    }
    // Close theme menu when clicking outside
    if (!event.target.closest('details.theme-picker')) {
      document.querySelectorAll('details.theme-picker[open]').forEach((d) => { d.open = false; });
    }
  });

  /* 1. True Multi-Layer 3D Perspective Tilt + Specular Gloss Sweep */
  const prefersReduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const isTouch = window.matchMedia('(pointer: coarse)').matches;

  if (!prefersReduced && !isTouch) {
    document.querySelectorAll('.card-3d').forEach((card) => {
      card.addEventListener('mousemove', (e) => {
        const rect = card.getBoundingClientRect();
        const px = (e.clientX - rect.left) / rect.width;
        const py = (e.clientY - rect.top) / rect.height;
        const rotY = (px - 0.5) * 14;
        const rotX = (0.5 - py) * 12;
        card.style.setProperty('--gx', `${(px * 100).toFixed(1)}%`);
        card.style.setProperty('--gy', `${(py * 100).toFixed(1)}%`);
        card.style.transform = `perspective(950px) rotateX(${rotX.toFixed(2)}deg) rotateY(${rotY.toFixed(2)}deg) translateY(-6px)`;
      });

      card.addEventListener('mouseleave', () => {
        card.style.transform = '';
      });
    });
  }

  /* 2. Reading Feedback (.votes button) + Springy WORTH ✓ Stamp */
  function syncWorthStamp(articleId, verdict) {
    document.querySelectorAll(`.feed-item[data-article-id="${CSS.escape(articleId)}"]`).forEach((card) => {
      card.classList.toggle('is-worth', verdict === 'worth');
    });
  }

  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('.votes button');
    if (!btn) return;
    const box = btn.closest('.votes');
    if (!box) return;

    const id = box.dataset.id;
    const verdict = btn.getAttribute('aria-pressed') === 'true' ? 'clear' : btn.value;
    const copies = document.querySelectorAll(`.votes[data-id="${CSS.escape(id)}"]`);

    for (const v of copies) {
      for (const b of v.querySelectorAll('button')) b.disabled = true;
    }

    try {
      const res = await fetch('/me/feedback/' + encodeURIComponent(id), {
        method: 'POST',
        body: new URLSearchParams({ revision: box.dataset.revision, verdict }),
      });
      if (!res.ok) throw new Error('save failed');
      for (const v of copies) {
        for (const b of v.querySelectorAll('button')) {
          b.setAttribute('aria-pressed', String(b.value === verdict));
        }
        const status = v.querySelector('small[role="status"]');
        if (status) {
          status.textContent = verdict === 'clear' ? '已撤销' : '已记录';
        }
      }
      syncWorthStamp(id, verdict);
    } catch {
      const status = box.querySelector('small[role="status"]');
      if (status) status.textContent = '未保存，请刷新重试';
    } finally {
      for (const v of copies) {
        for (const b of v.querySelectorAll('button')) b.disabled = false;
      }
    }
  });

  /* 3. Progressive Typography Enhancement for 1300-Word Markdown Analyses */
  const TIER_CLASSES = [
    ['直接可以接', 'tier-direct'],
    ['直接可接', 'tier-direct'],
    ['边学边做', 'tier-learn'],
    ['值得探索', 'tier-explore'],
    ['暂时不适合', 'tier-skip'],
  ];

  function enhanceAnalysis(container) {
    if (!container || container.dataset.enhanced === '1') return;
    container.dataset.enhanced = '1';

    container.querySelectorAll('a').forEach((a) => {
      const txt = a.textContent.trim();
      if (/^(原推|原评论|原文|来源)/.test(txt)) {
        a.classList.add('evidence-chip');
        if (!txt.includes('↗')) a.textContent = txt + ' ↗';
        a.setAttribute('target', '_blank');
        a.setAttribute('rel', 'noopener noreferrer');
      }
    });

    container.querySelectorAll('h2, h3').forEach((heading) => {
      if (heading.textContent.includes('信息卡')) {
        const next = heading.nextElementSibling;
        if (next && next.tagName === 'P') {
          next.classList.add('brief-callout');
        }
      }
    });

    container.querySelectorAll('p').forEach((p) => {
      if (
        p.childElementCount === 1 &&
        p.firstElementChild.tagName === 'STRONG' &&
        p.textContent.trim() === p.firstElementChild.textContent.trim() &&
        /^[1-7][.、\s]/.test(p.textContent.trim())
      ) {
        p.classList.add('q-heading');
      }
    });

    if (container.dataset.kind === 'job') {
      const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
      const nodes = [];
      let n;
      while ((n = walker.nextNode())) {
        if (TIER_CLASSES.some(([kw]) => n.nodeValue.includes(kw))) {
          nodes.push(n);
        }
      }
      for (const textNode of nodes) {
        const parent = textNode.parentNode;
        if (!parent || parent.classList?.contains('tier-badge')) continue;
        let html = textNode.nodeValue
          .replace(/&/g, '&amp;')
          .replace(/</g, '&lt;')
          .replace(/>/g, '&gt;');
        let changed = false;
        for (const [kw, cls] of TIER_CLASSES) {
          if (html.includes(kw)) {
            html = html.replaceAll(kw, `<span class="tier-badge ${cls}">${kw}</span>`);
            changed = true;
          }
        }
        if (changed) {
          const span = document.createElement('span');
          span.innerHTML = html;
          parent.replaceChild(span, textNode);
        }
      }
    }
  }

  document.querySelectorAll('.analysis').forEach(enhanceAnalysis);

  /* 4. Full-Screen Kinetic Curtain Reader Overlay (A24 × Loopsii) */
  const curtain = document.getElementById('curtainOverlay');
  const curtainTitle = document.getElementById('curtainTitle');
  const curtainBody = document.getElementById('curtainBody');
  const curtainScroll = document.getElementById('curtainScroll');
  const curtainFill = document.getElementById('curtainProgressFill');

  function openCurtain(tag, heroHtml, contentHtml, heroClass = '') {
    if (!curtain) return;
    curtainTitle.textContent = tag;
    curtainBody.innerHTML = `
      <div class="curtain-hero ${heroClass}">${heroHtml}</div>
      <div class="analysis">${contentHtml}</div>
    `;
    curtainBody.querySelectorAll('.analysis').forEach((el) => {
      el.dataset.enhanced = '0';
      if (heroClass.includes('is-job')) el.dataset.kind = 'job';
      enhanceAnalysis(el);
    });
    curtainScroll.scrollTop = 0;
    if (curtainFill) curtainFill.style.width = '0%';
    curtain.classList.add('open');
    document.body.style.overflow = 'hidden';
  }

  function closeCurtain() {
    if (!curtain) return;
    curtain.classList.remove('open');
    document.body.style.overflow = '';
  }

  if (curtainScroll && curtainFill) {
    curtainScroll.addEventListener('scroll', () => {
      const max = curtainScroll.scrollHeight - curtainScroll.clientHeight;
      curtainFill.style.width = max > 0 ? `${Math.min(100, (curtainScroll.scrollTop / max) * 100)}%` : '0%';
    });
  }

  document.addEventListener('click', (event) => {
    if (event.target.closest('[data-close-curtain]')) {
      closeCurtain();
      return;
    }

    const trigger = event.target.closest('[data-open-curtain]');
    if (!trigger) return;
    const caseWrap = trigger.closest('.case');
    const article = trigger.closest('article');
    const headline = article?.querySelector('.item-title')?.textContent?.trim() || '深度精读';
    const mode = trigger.dataset.openCurtain;

    if (mode === 'money' && caseWrap) {
      const mainEl = caseWrap.querySelector('[data-curtain-main]');
      const personalEl = caseWrap.querySelector('[data-curtain-personal]');
      const linksEl = caseWrap.querySelector('[data-curtain-links]');
      let body = mainEl ? mainEl.innerHTML : '';
      if (linksEl) {
        body += `<div style="margin-top:18px;display:flex;gap:12px;flex-wrap:wrap">${linksEl.innerHTML}</div>`;
      }
      if (personalEl) {
        body += `<div class="curtain-personal-box"><strong style="display:block;font-size:16px;margin-bottom:10px">★ 对我的启发（仅自己可见）</strong>${personalEl.innerHTML}</div>`;
      }
      openCurtain('BUSINESS DOSSIER // 1300 字商业拆解', `<h2>${headline}</h2>`, body);
    } else if (mode === 'personal' && caseWrap) {
      const personalEl = caseWrap.querySelector('[data-curtain-personal]');
      if (personalEl) {
        openCurtain('PERSONAL ACTION // 对我的启发', `<h2>${headline}</h2>`, personalEl.innerHTML, 'is-personal');
      }
    }
  });

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') closeCurtain();
  });

  /* 5. Layout View Mode Toggle (海报网格 vs 列表) */
  const gridEl = document.getElementById('studioGrid');
  document.addEventListener('click', (event) => {
    const btn = event.target.closest('[data-grid-mode]');
    if (!btn || !gridEl) return;
    const mode = btn.dataset.gridMode;
    gridEl.classList.toggle('mode-list', mode === 'list');
    document.querySelectorAll('[data-grid-mode]').forEach((b) => {
      b.classList.toggle('on', b.dataset.gridMode === mode);
    });
    try {
      localStorage.setItem('zhijian-grid-mode', mode);
    } catch {}
  });

  try {
    const savedMode = localStorage.getItem('zhijian-grid-mode');
    if (savedMode === 'list' && gridEl) {
      gridEl.classList.add('mode-list');
      document.querySelectorAll('[data-grid-mode]').forEach((b) => {
        b.classList.toggle('on', b.dataset.gridMode === 'list');
      });
    }
  } catch {}

  /* 6. Upwork Quick-Fill Keyword Chips */
  document.addEventListener('click', (event) => {
    const chip = event.target.closest('.chip-btn[data-term]');
    if (!chip) return;
    const input = chip.closest('.search-stage')?.querySelector('input[name="term"]');
    if (!input) return;
    input.value = chip.dataset.term;
    input.focus();
  });

  /* 7. On-Demand Upwork AI Delivery Analysis (Strictly User-Triggered) */
  document.addEventListener('click', async (event) => {
    const btn = event.target.closest('button[data-job]');
    if (!btn || btn.disabled) return;

    const wrap = btn.closest('.ai-box');
    const status = wrap?.querySelector('.ai-status');
    const progress = wrap?.querySelector('.ai-progress');
    const resultWrap = wrap?.querySelector('.ai-result-wrap');
    const body = resultWrap?.querySelector('.analysis');
    if (!body || !resultWrap) return;

    if (!body.hasChildNodes()) {
      btn.disabled = true;
      btn.textContent = '扫描分析中…';
      if (status) {
        status.classList.remove('is-error');
        status.textContent = '正在读取 Upwork 详情…';
      }

      let elapsed = 0;
      let timer = null;
      if (progress) {
        progress.hidden = false;
        const stageEl = progress.querySelector('[data-ai-stage]');
        const clockEl = progress.querySelector('[data-ai-clock]');
        if (stageEl) stageEl.textContent = '正在读取 Upwork 任务全文与合同条件…';
        if (clockEl) clockEl.textContent = '0s';
        timer = window.setInterval(() => {
          elapsed += 1;
          if (clockEl) clockEl.textContent = `${elapsed}s`;
          if (elapsed === 4 && stageEl) {
            stageEl.textContent = 'DeepSeek Flash 正在评估交付方案与工时…';
          } else if (elapsed === 15 && stageEl) {
            stageEl.textContent = '深度拆解约 1300 字，请稍候…';
          }
        }, 1000);
      }

      try {
        const response = await fetch(
          '/upwork/analyze/' + encodeURIComponent(btn.dataset.job),
          { method: 'POST' }
        );
        const data = await response.json();
        if (!response.ok) throw new Error(data.detail || '分析失败，请稍后重试');
        body.innerHTML = data.html;
        body.dataset.kind = 'job';
        enhanceAnalysis(body);
        if (status) status.textContent = 'DeepSeek Flash · 工时为估算';
      } catch (error) {
        if (status) {
          status.classList.add('is-error');
          status.textContent =
            error instanceof SyntaxError
              ? '请求失败，请刷新后重试。'
              : error.message;
        }
        btn.textContent = '重试分析';
        return;
      } finally {
        if (timer) window.clearInterval(timer);
        if (progress) progress.hidden = true;
        btn.disabled = false;
      }
    }

    const willShow = resultWrap.hidden;
    resultWrap.hidden = !willShow;
    btn.setAttribute('aria-expanded', String(willShow));
    btn.textContent = willShow ? '收起分析' : '展开分析';
  });

  document.addEventListener('click', (event) => {
    const popBtn = event.target.closest('[data-job-curtain]');
    if (!popBtn) return;
    const article = popBtn.closest('article');
    const body = popBtn.closest('.ai-result-wrap')?.querySelector('.analysis');
    const title = article?.querySelector('.item-title')?.textContent?.trim() || 'Upwork 交付拆解';
    if (body) {
      openCurtain('DEEPSEEK FLASH // 交付可行性拆解', `<h2>${title}</h2>`, body.innerHTML, 'is-job');
    }
  });

  document.addEventListener('click', (event) => {
    const collapseBtn = event.target.closest('[data-collapse-ai]');
    if (!collapseBtn) return;
    const wrap = collapseBtn.closest('.ai-box');
    const trigger = wrap?.querySelector('button[data-job]');
    const resultWrap = wrap?.querySelector('.ai-result-wrap');
    if (resultWrap && trigger) {
      resultWrap.hidden = true;
      trigger.setAttribute('aria-expanded', 'false');
      trigger.textContent = '展开分析';
    }
  });

  /* 8. Password Visibility Toggle */
  document.addEventListener('click', (event) => {
    const toggle = event.target.closest('.pw-toggle');
    if (!toggle) return;
    const input = toggle.parentElement?.querySelector('input');
    if (!input) return;
    const isPassword = input.type === 'password';
    input.type = isPassword ? 'text' : 'password';
    toggle.textContent = isPassword ? '隐藏' : '显示';
    toggle.setAttribute('aria-pressed', String(isPassword));
  });

  /* 9. Admin Review Counter */
  const reviewForm = document.querySelector('form[action="/admin/publish"]');
  if (reviewForm) {
    const countEls = reviewForm.querySelectorAll('[data-selected-count]');
    const toggleAll = reviewForm.querySelector('[data-select-all]');
    const checkboxes = () => Array.from(reviewForm.querySelectorAll('input[name="revisions"]'));

    const syncCount = () => {
      const boxes = checkboxes();
      const checked = boxes.filter((c) => c.checked).length;
      countEls.forEach((el) => {
        el.textContent = `已选中 ${checked} / ${boxes.length} 篇`;
      });
      if (toggleAll) {
        toggleAll.checked = boxes.length > 0 && checked === boxes.length;
        toggleAll.indeterminate = checked > 0 && checked < boxes.length;
      }
    };

    reviewForm.addEventListener('change', (e) => {
      if (e.target === toggleAll) {
        checkboxes().forEach((c) => {
          c.checked = toggleAll.checked;
        });
      }
      syncCount();
    });
    syncCount();
  }

  /* 10. Desktop Keyboard Shortcuts (j / k / o / /) */
  let focusIndex = -1;
  document.addEventListener('keydown', (event) => {
    const tag = event.target?.tagName;
    if (
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      tag === 'INPUT' ||
      tag === 'TEXTAREA' ||
      tag === 'SELECT' ||
      event.target?.isContentEditable
    ) {
      return;
    }

    if (event.key === '/') {
      const searchInput = document.querySelector('input[name="term"]');
      if (searchInput) {
        event.preventDefault();
        searchInput.focus();
        searchInput.select();
      }
      return;
    }

    const items = Array.from(document.querySelectorAll('.feed-item'));
    if (!items.length) return;

    if (event.key === 'j' || event.key === 'k') {
      event.preventDefault();
      items.forEach((el) => el.classList.remove('is-focused'));
      focusIndex = event.key === 'j'
        ? Math.min(focusIndex + 1, items.length - 1)
        : Math.max(focusIndex - 1, 0);
      const target = items[focusIndex];
      target.classList.add('is-focused');
      target.scrollIntoView({ behavior: 'smooth', block: 'center' });
    } else if (event.key === 'o' && focusIndex >= 0 && items[focusIndex]) {
      const link = items[focusIndex].querySelector('.item-title a');
      if (link?.href) window.open(link.href, '_blank', 'noopener,noreferrer');
    }
  });
})();
