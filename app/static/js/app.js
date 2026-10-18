document.addEventListener('DOMContentLoaded', function() {
    var csrfMeta = document.querySelector('meta[name="csrf-token"]');
    var csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : null;

    if (csrfToken) {
        document.querySelectorAll('form[method="POST"], form[method="post"]').forEach(function(form) {
            if (!form.querySelector('input[name="csrf_token"]')) {
                var input = document.createElement('input');
                input.type = 'hidden';
                input.name = 'csrf_token';
                input.value = csrfToken;
                form.appendChild(input);
            }
        });
    }

    function normalizeText(value) {
        // NFD \u015f/\u011f/\u00fc/\u00f6/\u00e7'yi ayr\u0131\u015ft\u0131r\u0131r; noktas\u0131z "\u0131" ayr\u0131\u015fmad\u0131\u011f\u0131 i\u00e7in ayr\u0131ca
        // "i"ye indirgenir ki "pinar" aramas\u0131 "P\u0131nar"\u0131 bulsun.
        return (value || '')
            .toString()
            .toLowerCase()
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .replace(/\u0131/g, 'i');
    }

    // Typeahead for selects with many options
    document.querySelectorAll('select.js-searchable-select').forEach(function(select) {
        if (select.dataset.searchReady === '1') {
            return;
        }

        var placeholder = select.dataset.searchPlaceholder || 'Yazarak ara...';
        var options = Array.from(select.options).filter(function(opt) {
            return opt.value;
        });

        var wrapper = document.createElement('div');
        wrapper.className = 'typeahead-wrapper';

        var input = document.createElement('input');
        input.type = 'text';
        input.className = 'form-control mb-2';
        input.placeholder = placeholder;
        input.autocomplete = 'off';

        var list = document.createElement('div');
        list.className = 'typeahead-list list-group shadow-sm';

        // Set initial value in input
        if (select.value) {
            var selectedOption = options.find(function(opt) { return opt.value === select.value; });
            if (selectedOption) {
                input.value = selectedOption.textContent.trim();
            }
        }

        // Hide the original select (but keep id, name, and option elements intact!)
        select.classList.add('d-none');

        // Insert wrapper before select
        select.parentNode.insertBefore(wrapper, select);
        wrapper.appendChild(input);
        wrapper.appendChild(list);
        wrapper.appendChild(select); // move select inside wrapper for tidy hierarchy

        function renderList(query) {
            var nq = normalizeText(query);
            var matches = options.filter(function(opt) {
                return !nq || normalizeText(opt.textContent).indexOf(nq) !== -1;
            }).slice(0, 100);

            list.innerHTML = '';
            if (!matches.length) {
                list.style.display = 'none';
                return;
            }

            matches.forEach(function(opt) {
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.className = 'list-group-item list-group-item-action';
                btn.textContent = opt.textContent.trim();
                btn.addEventListener('mousedown', function() {
                    select.value = opt.value;
                    input.value = opt.textContent.trim();
                    list.style.display = 'none';
                    // Dispatch change event on the original select so page scripts trigger
                    select.dispatchEvent(new Event('change', { bubbles: true }));
                });
                list.appendChild(btn);
            });

            list.style.display = 'block';
        }

        input.addEventListener('input', function() {
            select.value = ''; // clear select until an item is explicitly clicked
            select.dispatchEvent(new Event('change', { bubbles: true }));
            renderList(input.value);
        });

        input.addEventListener('focus', function() {
            renderList(input.value);
        });

        input.addEventListener('blur', function() {
            window.setTimeout(function() {
                list.style.display = 'none';
                // If user blurs without picking an item and has typed something that doesn't match, or cleared it
                if (!select.value) {
                    input.value = '';
                } else {
                    var selectedOption = options.find(function(opt) { return opt.value === select.value; });
                    if (selectedOption) {
                        input.value = selectedOption.textContent.trim();
                    }
                }
            }, 120);
        });

        select.dataset.searchReady = '1';
    });

    // Preserve the selected doctor view when search replaces the results.
    var partyView = 'grid';
    try { partyView = localStorage.getItem('parties_view_mode') === 'table' ? 'table' : 'grid'; } catch (err) {}
    function applyPartyView() {
        var container = document.getElementById('partiesContainer');
        if (container) container.dataset.view = partyView;
        document.querySelectorAll('#partiesViewToggle [data-view]').forEach(function(button) {
            var active = button.dataset.view === partyView;
            button.classList.toggle('active', active);
            button.setAttribute('aria-pressed', String(active));
        });
    }
    document.querySelectorAll('#partiesViewToggle [data-view]').forEach(function(button) {
        button.addEventListener('click', function() {
            partyView = button.dataset.view;
            try { localStorage.setItem('parties_view_mode', partyView); } catch (err) {}
            applyPartyView();
        });
    });
    applyPartyView();

    // Live server-side search for paginated lists — no page reload.
    // A client-only row filter can only see the current page's rows, so
    // typing "ö" would never reveal matches on other pages. Instead we fetch
    // just the results fragment (Turkish-aware search across the whole table)
    // and swap it in, keeping the input, focus and scroll position intact.
    document.querySelectorAll('input.js-live-search').forEach(function(input) {
        var form = input.closest('form');
        var results = document.querySelector(input.getAttribute('data-results') || '');
        if (!form || !results || !window.fetch || !window.DOMParser) {
            return; // no JS support: the form still submits normally
        }

        var delay = parseInt(input.getAttribute('data-search-delay'), 10) || 250;
        var timer = null;
        var controller = null;

        function swapResults(html) {
            var parsed = new DOMParser().parseFromString(html, 'text/html');
            var nodes = Array.prototype.slice.call(parsed.body.childNodes);
            results.replaceChildren();
            nodes.forEach(function(node) {
                results.appendChild(document.importNode(node, true));
            });
            applyPartyView();
            results.querySelectorAll('.table-responsive').forEach(function(table) { table.tabIndex = 0; });
        }

        function runSearch() {
            var params = new URLSearchParams(new FormData(form));
            params.set('partial', '1');

            if (controller) {
                controller.abort(); // drop the in-flight, now-stale request
            }
            controller = new AbortController();
            results.setAttribute('aria-busy', 'true');

            fetch(form.action + '?' + params.toString(), {
                signal: controller.signal,
                headers: { 'X-Requested-With': 'fetch' },
                credentials: 'same-origin'
            })
                .then(function(response) { return response.text(); })
                .then(function(html) {
                    swapResults(html);
                    results.removeAttribute('aria-busy');
                    // Keep the address bar in sync so refresh/bookmark works,
                    // without pushing a history entry per keystroke.
                    params.delete('partial');
                    var query = params.toString();
                    window.history.replaceState({}, '', form.action + (query ? '?' + query : ''));
                })
                .catch(function(error) {
                    if (error.name !== 'AbortError') {
                        results.removeAttribute('aria-busy');
                    }
                });
        }

        input.addEventListener('input', function() {
            clearTimeout(timer);
            timer = setTimeout(runSearch, delay);
        });

        // Enter would reload the page; results are already live.
        input.addEventListener('keydown', function(event) {
            if (event.key === 'Enter') {
                event.preventDefault();
                clearTimeout(timer);
                runSearch();
            }
        });
    });

    // Generic checkbox list filter
    document.querySelectorAll('input.js-checkbox-filter').forEach(function(input) {
        var targetSelector = input.getAttribute('data-target');
        if (!targetSelector) {
            return;
        }

        var items = document.querySelectorAll(targetSelector);
        input.addEventListener('input', function() {
            var q = normalizeText(input.value.trim());
            items.forEach(function(item) {
                var text = normalizeText(item.textContent || '');
                item.style.display = !q || text.indexOf(q) !== -1 ? '' : 'none';
            });
        });
    });

    // Auto-dismiss alerts after 5 seconds
    document.querySelectorAll('.alert-dismissible').forEach(function(alert) {
        setTimeout(function() {
            var bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
            bsAlert.close();
        }, 5000);
    });

    // ── Dark mode toggle ──────────────────────────────────────
    // Tercih yoksa tema sistemi izler (head'deki satır içi betik ilk boyamada uygular).
    var themeToggles = document.querySelectorAll('.theme-toggle');
    function syncThemeIcons() {
        var dark = document.documentElement.getAttribute('data-bs-theme') === 'dark';
        themeToggles.forEach(function(button) {
            var icon = button.querySelector('i');
            if (icon) icon.className = dark ? 'bi bi-sun' : 'bi bi-moon-stars';
        });
    }
    themeToggles.forEach(function(button) {
        button.addEventListener('click', function() {
            var next = document.documentElement.getAttribute('data-bs-theme') === 'dark' ? 'light' : 'dark';
            function apply() {
                document.documentElement.setAttribute('data-bs-theme', next);
                try { localStorage.setItem('makro-theme', next); } catch (err) {}
                syncThemeIcons();
            }
            var calm = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
            if (!document.startViewTransition || calm) { apply(); return; }
            // Yeni tema düğmeden yayılan bir daireyle açılır.
            var rect = button.getBoundingClientRect();
            var x = rect.left + rect.width / 2;
            var y = rect.top + rect.height / 2;
            var radius = Math.hypot(Math.max(x, window.innerWidth - x), Math.max(y, window.innerHeight - y));
            // Geceye: yeni (koyu) görünüm düğmeden büyür. Gündüze: eski (koyu) görünüm düğmeye doğru küçülüp batar.
            var toDark = next === 'dark';
            var root = document.documentElement;
            root.classList.add('is-theme-switching');
            root.classList.toggle('is-theme-to-light', !toDark);
            var transition = document.startViewTransition(apply);
            transition.finished.finally(function() { root.classList.remove('is-theme-switching', 'is-theme-to-light'); });
            transition.ready.then(function() {
                var small = 'circle(0px at ' + x + 'px ' + y + 'px)';
                var big = 'circle(' + radius + 'px at ' + x + 'px ' + y + 'px)';
                root.animate(
                    {clipPath: toDark ? [small, big] : [big, small]},
                    {
                        duration: toDark ? 520 : 620,
                        easing: toDark ? 'cubic-bezier(0.2, 0.7, 0.2, 1)' : 'cubic-bezier(0.55, 0, 0.75, 0.3)',
                        pseudoElement: toDark ? '::view-transition-new(root)' : '::view-transition-old(root)'
                    }
                );
            });
        });
    });
    syncThemeIcons();

    // ── Confirm modal (replaces browser native confirm()) ─────
    var deleteModalEl = document.getElementById('confirmDeleteModal');
    if (deleteModalEl) {
        var deleteModal = new bootstrap.Modal(deleteModalEl);
        var pendingForm = null;
        var pendingSubmitter = null;

        function prepareConfirmModal(el) {
            var msg = el.getAttribute('data-confirm') || 'Bu işlemi gerçekleştirmek istediğinize emin misiniz?';
            var title = el.getAttribute('data-confirm-title');
            var btnText = el.getAttribute('data-confirm-btn');
            var btnClass = el.getAttribute('data-confirm-btn-class');
            var iconClass = el.getAttribute('data-confirm-icon');

            // Tür, metindeki kelimelerden değil işlemin kendisinden belirlenir: önce silme/geri alma
            // (kırmızı düğme veya silme adresi), sonra WhatsApp, sonra diğer gönderimler.
            var form = el.tagName === 'FORM' ? el : el.form;
            var action = ((form && form.getAttribute('action')) || el.getAttribute('href') || '').toLowerCase();
            var button = el.tagName === 'FORM' ? el.querySelector('[type="submit"], button:not([type])') : el;
            var dangerButton = !!(button && button.className && /btn-(outline-)?danger|text-danger/.test(button.className));
            var kind = el.getAttribute('data-confirm-kind');
            if (!kind) {
                if (dangerButton || /\/(delete|sil|void|unmark|iptal)(\/|$|\?)|\/delete-|\/sil\b|bulk.*delete/.test(action)) kind = 'delete';
                else if (/email|e-posta/i.test(action + ' ' + msg)) kind = 'send';
                else if (/whatsapp/i.test(msg) || /whatsapp|\/send/.test(action)) kind = 'whatsapp';
                else if (/gönder/i.test(msg)) kind = 'send';
                else kind = 'confirm';
            }
            var presets = {
                'delete': ['Silme onayı', 'Evet, sil', 'btn-danger', 'bi-trash'],
                'whatsapp': ['WhatsApp gönderim onayı', 'Evet, gönder', 'btn-success', 'bi-whatsapp'],
                'send': ['Gönderim onayı', 'Evet, gönder', 'btn-primary', 'bi-send'],
                'confirm': ['İşlem onayı', 'Evet, onayla', 'btn-primary', 'bi-check-circle']
            }[kind] || ['İşlem onayı', 'Evet, onayla', 'btn-primary', 'bi-check-circle'];
            title = title || presets[0];
            btnText = btnText || presets[1];
            btnClass = btnClass || presets[2];
            iconClass = iconClass || presets[3];

            var titleEl = document.getElementById('confirmModalTitle');
            var messageEl = document.getElementById('confirmDeleteMessage');
            var iconEl = document.getElementById('confirmModalIcon');
            var confirmBtn = document.getElementById('confirmDeleteBtn');
            var btnTextEl = document.getElementById('confirmModalBtnText');
            var btnIconEl = document.getElementById('confirmModalBtnIcon');

            if (messageEl) messageEl.textContent = msg;
            if (titleEl) titleEl.textContent = title;
            if (iconEl) iconEl.className = 'bi ' + iconClass + ' me-2';
            if (confirmBtn) confirmBtn.className = 'btn btn-sm ' + btnClass;
            if (btnTextEl) btnTextEl.textContent = btnText;
            if (btnIconEl) btnIconEl.className = 'bi ' + iconClass + ' me-1';
        }

        document.querySelectorAll('form[data-confirm], [data-confirm]').forEach(function(el) {
            if (el.tagName === 'FORM') {
                el.addEventListener('submit', function(e) {
                    if (el.dataset.confirmed === 'true') {
                        el.dataset.confirmed = 'false';
                        return;
                    }
                    e.preventDefault();
                    pendingForm = el;
                    pendingSubmitter = null;
                    prepareConfirmModal(el);
                    deleteModal.show();
                });
            } else if (el.tagName === 'BUTTON' || el.tagName === 'A' || el.tagName === 'INPUT') {
                el.addEventListener('click', function(e) {
                    if (el.dataset.confirmed === 'true') {
                        el.dataset.confirmed = 'false';
                        return;
                    }
                    e.preventDefault();
                    pendingForm = el.form || null;
                    pendingSubmitter = el;
                    prepareConfirmModal(el);
                    deleteModal.show();
                });
            }
        });

        var confirmBtn = document.getElementById('confirmDeleteBtn');
        if (confirmBtn) {
            confirmBtn.addEventListener('click', function() {
                if (pendingSubmitter && pendingSubmitter.tagName === 'A' && pendingSubmitter.href) {
                    window.location.href = pendingSubmitter.href;
                } else if (pendingSubmitter && pendingForm) {
                    pendingSubmitter.dataset.confirmed = 'true';
                    pendingSubmitter.click();
                } else if (pendingForm) {
                    pendingForm.dataset.confirmed = 'true';
                    pendingForm.submit();
                }
                deleteModal.hide();
            });
        }
    }

    // ── Currency input mask ───────────────────────────────────
    document.querySelectorAll('input[data-currency-mask]').forEach(function(input) {
        input.setAttribute('inputmode', 'decimal');
        input.setAttribute('pattern', '[0-9]*[.,]?[0-9]*');
        input.addEventListener('input', function() {
            var val = input.value.replace(/[^\d.,]/g, '');
            // Normalize comma to dot for consistency
            var parts = val.split(/[.,]/);
            if (parts.length > 2) {
                val = parts[0] + '.' + parts.slice(1).join('');
            }
            input.value = val;
        });
    });

    // ── Scrollable table wrappers must be keyboard-reachable ──
    // (axe-core: scrollable-region-focusable)
    document.querySelectorAll('.table-responsive').forEach(function(el) {
        if (!el.hasAttribute('tabindex')) {
            el.setAttribute('tabindex', '0');
        }
    });

    // ── Inline form validation feedback ──────────────────────
    document.querySelectorAll('form.needs-validation').forEach(function(form) {
        form.addEventListener('submit', function(e) {
            if (!form.checkValidity()) {
                e.preventDefault();
                e.stopPropagation();
            }
            form.classList.add('was-validated');
        });
    });

    document.querySelectorAll('[data-select-on-focus]').forEach(function(input) {
        input.addEventListener('focus', function() { input.select(); });
        if (document.activeElement === input) input.select();
    });

    // Global navigation and form shortcuts avoid text fields and confirmation actions.
    document.addEventListener('keydown', function(event) {
        var editing = event.target.matches('input, textarea, select, [contenteditable="true"]');
        if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
            var palette = document.getElementById('commandPaletteModal');
            if (palette) { event.preventDefault(); bootstrap.Modal.getOrCreateInstance(palette).toggle(); }
        } else if ((event.metaKey || event.ctrlKey) && event.key === 'Enter' && editing) {
            var form = event.target.closest('form');
            if (form && !form.hasAttribute('data-confirm') && !form.querySelector('[data-confirm]')) {
                event.preventDefault();
                var saveNew = event.shiftKey ? form.querySelector('[data-submit-new]') : null;
                if (saveNew) { form.requestSubmit(saveNew); } else { form.requestSubmit(); }
            }
        } else if (!editing && !document.querySelector('.modal.show')) {
            if (event.key === '/') {
                var search = document.querySelector('#doctor-search, #doctor-workorder-query, #workorder-search, #catalog-search, input[name="search"]');
                if (search) { event.preventDefault(); search.focus(); search.select(); }
            } else if (event.altKey && (event.code === 'KeyT' || event.code === 'KeyK')) {
                event.preventDefault();
                window.location.href = event.code === 'KeyT' ? '/payments/collect' : '/makbuzlar/kapanis';
            } else if (event.altKey && event.code === 'KeyN') {
                var action = document.querySelector('[data-shortcut-new]');
                if (action) { event.preventDefault(); action.click(); }
            } else if (event.key === '?') {
                var help = document.getElementById('shortcutsModal');
                if (help) { event.preventDefault(); bootstrap.Modal.getOrCreateInstance(help).show(); }
            }
        }
    });

    var cmdModal = document.getElementById('commandPaletteModal');
    if (cmdModal) {
        var cmdInput = document.getElementById('cmdPaletteInput');
        var cmdResults = document.getElementById('cmdPaletteResults');
        var defaultDestinations = cmdResults.innerHTML;
        var destinationLinks = Array.from(cmdResults.querySelectorAll('a')).map(function(link) { return link.cloneNode(true); });
        var debounceTimer;
        var commandRequest;
        var requestNumber = 0;
        cmdModal.addEventListener('shown.bs.modal', function() { cmdInput.focus(); });
        cmdModal.addEventListener('keydown', function(event) {
            var links = Array.from(cmdResults.querySelectorAll('a'));
            if (!links.length) return;
            var index = links.indexOf(document.activeElement);
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                var step = event.key === 'ArrowDown' ? 1 : -1;
                links[index < 0 ? (step > 0 ? 0 : links.length - 1) : (index + step + links.length) % links.length].focus();
            } else if (event.key === 'Enter' && !event.altKey && document.activeElement === cmdInput) {
                event.preventDefault(); links[0].click();
            }
        });
        cmdInput.addEventListener('input', function() {
            clearTimeout(debounceTimer);
            if (commandRequest) commandRequest.abort();
            var number = ++requestNumber;
            var query = cmdInput.value.trim();
            if (!query) { cmdResults.innerHTML = defaultDestinations; cmdResults.dispatchEvent(new Event('makro:defaults')); return; }
            debounceTimer = setTimeout(function() {
                commandRequest = new AbortController();
                cmdResults.textContent = 'Aranıyor…';
                fetch('/api/v1/search?q=' + encodeURIComponent(query), {signal: commandRequest.signal})
                    .then(function(response) { if (!response.ok) throw new Error('search'); return response.json(); })
                    .then(function(data) {
                        if (number !== requestNumber) return;
                        var items = data.items || data.data || [];
                        cmdResults.replaceChildren();
                        var group = document.createElement('div'); group.className = 'list-group list-group-flush';
                        destinationLinks.filter(function(link) { return normalizeText(link.textContent).includes(normalizeText(query)); }).forEach(function(link) { group.appendChild(link.cloneNode(true)); });
                        items.slice(0, 10).forEach(function(item) {
                            var link = document.createElement('a');
                            link.className = 'list-group-item list-group-item-action d-flex align-items-center justify-content-between';
                            link.href = item.url;
                            var title = document.createElement('span'); title.textContent = item.name || item.display_name || 'Kayıt';
                            if (item.subtitle) { var sub = document.createElement('small'); sub.textContent = item.subtitle; title.appendChild(sub); }
                            var type = document.createElement('small'); type.className = 'ms-3'; type.textContent = {'dentist': 'Doktor', 'party': 'Doktor', 'work_order': 'İş emri', 'patient': 'Hasta'}[item.type] || item.type || '';
                            link.append(title, type); group.appendChild(link);
                        });
                        if (group.childElementCount) cmdResults.appendChild(group);
                        else { var empty = document.createElement('p'); empty.className = 'text-muted p-3 mb-0 small'; empty.textContent = 'Sonuç bulunamadı. Farklı bir ad veya hasta adı deneyin.'; cmdResults.appendChild(empty); }
                    }).catch(function(error) { if (error.name !== 'AbortError' && number === requestNumber) cmdResults.textContent = 'Arama tamamlanamadı. Yeniden deneyin.'; });
            }, 180);
        });
    }

    // Settings sections retain deep links used by save and backup actions.
    var settingsRoot = document.querySelector('[data-settings]');
    if (settingsRoot) {
        var settingsPanels = Array.from(settingsRoot.querySelectorAll('[data-settings-group]'));
        var settingsLinks = Array.from(settingsRoot.querySelectorAll('[data-settings-target]'));
        function showSettingsSection(hash) {
            var target = settingsPanels.find(function(panel) { return '#' + panel.id === hash; }) || settingsPanels[0];
            settingsPanels.forEach(function(panel) { panel.hidden = panel.dataset.settingsGroup !== target.dataset.settingsGroup; });
            target.open = true;
            settingsLinks.forEach(function(link) {
                var active = link.dataset.settingsTarget === target.dataset.settingsGroup;
                if (active) link.setAttribute('aria-current', 'page');
                else link.removeAttribute('aria-current');
            });
        }
        settingsLinks.forEach(function(link) {
            link.addEventListener('click', function(event) {
                event.preventDefault();
                history.replaceState({}, '', link.hash);
                showSettingsSection(link.hash);
            });
        });
        window.addEventListener('hashchange', function() { showSettingsSection(location.hash); });
        showSettingsSection(location.hash);
    }

    // ── İpucu baloncuğu: [data-tip] (satır sonları korunur) ──
    var tipEl = null;
    function showTip(target) {
        var text = target.getAttribute('data-tip');
        if (!text) return;
        if (!tipEl) {
            tipEl = document.createElement('div');
            tipEl.className = 'tip-bubble';
            tipEl.setAttribute('role', 'tooltip');
            tipEl.id = 'tip-bubble';
            document.body.appendChild(tipEl);
        }
        tipEl.textContent = text;
        tipEl.classList.remove('is-visible');
        var rect = target.getBoundingClientRect();
        tipEl.style.left = '0px';
        tipEl.style.top = '0px';
        var width = tipEl.offsetWidth;
        var height = tipEl.offsetHeight;
        var left = Math.min(Math.max(8, rect.left + rect.width / 2 - width / 2), window.innerWidth - width - 8);
        var top = rect.top - height - 10;
        tipEl.classList.toggle('is-below', top < 8);
        if (top < 8) top = rect.bottom + 10;
        tipEl.style.left = left + 'px';
        tipEl.style.top = top + 'px';
        target.setAttribute('aria-describedby', 'tip-bubble');
        requestAnimationFrame(function () { tipEl.classList.add('is-visible'); });
    }
    function hideTip(target) {
        if (tipEl) tipEl.classList.remove('is-visible');
        if (target) target.removeAttribute('aria-describedby');
    }
    document.addEventListener('mouseover', function (e) {
        var target = e.target.closest('[data-tip]');
        if (target && !target.contains(e.relatedTarget)) showTip(target);
    });
    document.addEventListener('mouseout', function (e) {
        var target = e.target.closest('[data-tip]');
        if (target && !target.contains(e.relatedTarget)) hideTip(target);
    });
    document.addEventListener('focusin', function (e) { var t = e.target.closest('[data-tip]'); if (t) showTip(t); });
    document.addEventListener('focusout', function (e) { var t = e.target.closest('[data-tip]'); if (t) hideTip(t); });
    window.addEventListener('scroll', function () { hideTip(null); }, true);

    // ── Doktor seçici (iş emri ve tahsilat formları) ─────────
    // <input data-party-picker="<json script id>" data-picker-target="<hidden id>"
    //        [data-picker-focus="<selector>"] [data-picker-navigate="/yol?party_id={id}">
    function foldTr(value) {
        return (value || '').toString().toLocaleLowerCase('tr').replace(/ı/g, 'i').normalize('NFD').replace(/[̀-ͯ]/g, '');
    }
    document.querySelectorAll('[data-party-picker]').forEach(function(input) {
        var source = document.getElementById(input.dataset.partyPicker);
        var options = [];
        try { options = JSON.parse(source ? source.textContent : '[]'); } catch (err) { options = []; }
        var hidden = document.getElementById(input.dataset.pickerTarget);
        var menu = document.getElementById(input.getAttribute('aria-controls'));
        if (!hidden || !menu) return;
        var active = -1;
        var blurTimer = null;

        function close() { menu.style.display = 'none'; input.setAttribute('aria-expanded', 'false'); }
        function choose(index) {
            var option = menu.querySelectorAll('button')[index];
            if (!option) return;
            hidden.value = option.dataset.id;
            input.value = option.dataset.name;
            input.setCustomValidity('');
            close();
            if (input.dataset.pickerNavigate) {
                window.location.href = input.dataset.pickerNavigate.replace('{id}', encodeURIComponent(option.dataset.id));
                return;
            }
            var next = input.dataset.pickerFocus && document.querySelector(input.dataset.pickerFocus);
            if (next) next.focus();
        }
        function render(query) {
            var q = foldTr(query);
            var matches = options.filter(function(o) { return !q || foldTr([o.name, o.phone, o.tax_id].filter(Boolean).join(' ')).indexOf(q) !== -1; }).slice(0, 30);
            menu.innerHTML = '';
            active = -1;
            if (!matches.length) { close(); return; }
            matches.forEach(function(o, index) {
                var btn = document.createElement('button');
                btn.type = 'button';
                btn.id = input.id + '-option-' + index;
                btn.className = 'list-group-item list-group-item-action treatment-picker__option';
                btn.setAttribute('role', 'option');
                btn.dataset.id = o.id;
                btn.dataset.name = o.name;
                var name = document.createElement('span');
                name.textContent = o.name;
                btn.appendChild(name);
                if (o.meta) {
                    var meta = document.createElement('small');
                    meta.textContent = o.meta;
                    btn.appendChild(meta);
                }
                btn.addEventListener('mousedown', function(e) { e.preventDefault(); clearTimeout(blurTimer); choose(index); });
                menu.appendChild(btn);
            });
            menu.style.display = 'block';
            input.setAttribute('aria-expanded', 'true');
        }
        input.addEventListener('input', function() { hidden.value = ''; render(input.value); });
        input.addEventListener('focus', function() { input.select(); render(hidden.value ? '' : input.value); });
        input.addEventListener('blur', function() { blurTimer = setTimeout(close, 250); });
        input.addEventListener('keydown', function(event) {
            var buttons = Array.from(menu.querySelectorAll('button'));
            if (event.key === 'Escape') { close(); return; }
            if (event.metaKey || event.ctrlKey || menu.style.display === 'none' || !buttons.length) return;
            if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                event.preventDefault();
                var step = event.key === 'ArrowDown' ? 1 : -1;
                active = active < 0 ? (step > 0 ? 0 : buttons.length - 1) : (active + step + buttons.length) % buttons.length;
                buttons.forEach(function(b, i) {
                    b.classList.toggle('is-keyboard-active', i === active);
                    b.setAttribute('aria-selected', String(i === active));
                });
                input.setAttribute('aria-activedescendant', buttons[active].id);
                buttons[active].scrollIntoView({block: 'nearest'});
            } else if (event.key === 'Enter') {
                event.preventDefault();
                choose(active < 0 ? 0 : active);
            }
        });
        var form = input.closest('form');
        if (form) {
            form.addEventListener('submit', function(event) {
                if (!hidden.value) {
                    event.preventDefault();
                    input.setCustomValidity('Listeden bir doktor seçin.');
                    input.reportValidity();
                }
            });
        }
    });

    // ── Hareket: sayaçlar, bildirimler, kutlamalar ───────────
    var reduceMotion = !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);

    function tokenColor(name, fallback) {
        var value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
        return value || fallback;
    }

    // Konfeti; "coins" seçeneği tahsilatta yuvarlak "para" parçaları atar.
    function confetti(origin, options) {
        if (reduceMotion || !document.body.animate) return;
        options = options || {};
        var rect = origin && origin.getBoundingClientRect ? origin.getBoundingClientRect() : null;
        var x0 = rect ? rect.left + rect.width / 2 : window.innerWidth / 2;
        var y0 = rect ? rect.top + rect.height / 2 : window.innerHeight / 3;
        var colors = options.coins
            ? [tokenColor('--warn', '#a8640a'), '#e9b949', '#f4d27a', tokenColor('--pos', '#0f7a57')]
            : [tokenColor('--accent', '#4b3fdc'), tokenColor('--pos', '#0f7a57'), tokenColor('--warn', '#a8640a'), tokenColor('--chart-2', '#8f86f0'), tokenColor('--neg', '#bf3a2b')];
        var layer = document.createElement('div');
        layer.className = 'confetti-layer';
        layer.setAttribute('aria-hidden', 'true');
        document.body.appendChild(layer);
        var count = options.count || 70;
        var finished = 0;
        for (var i = 0; i < count; i++) {
            var piece = document.createElement('span');
            piece.className = 'confetti-piece' + (options.coins && i % 3 === 0 ? ' is-coin' : '');
            piece.style.background = colors[i % colors.length];
            layer.appendChild(piece);
            var angle = Math.random() * Math.PI * 2;
            var power = 90 + Math.random() * 220;
            var dx = Math.cos(angle) * power;
            var rise = Math.sin(angle) * power * 0.6 + 120 + Math.random() * 120;
            var spin = (Math.random() - 0.5) * 1080;
            var animation = piece.animate([
                {transform: 'translate(' + x0 + 'px,' + y0 + 'px) rotate(0deg)', opacity: 1},
                {transform: 'translate(' + (x0 + dx * 0.7) + 'px,' + (y0 - rise) + 'px) rotate(' + spin / 2 + 'deg)', opacity: 1, offset: 0.35},
                {transform: 'translate(' + (x0 + dx) + 'px,' + (y0 + 260 + Math.random() * 220) + 'px) rotate(' + spin + 'deg)', opacity: 0}
            ], {duration: 1500 + Math.random() * 900, easing: 'cubic-bezier(0.2, 0.6, 0.4, 1)', delay: Math.random() * 120});
            animation.onfinish = function() {
                finished += 1;
                if (finished === count) layer.remove();
            };
        }
    }

    // ₺1.234,56 / -₺280,00 / 42 gibi değerleri sıfırdan sayarak gösterir.
    function countUp(el) {
        if (reduceMotion || el.children.length) return;
        var text = el.textContent.trim();
        var match = text.match(/^(-?)(₺?)(\d{1,3}(?:\.\d{3})*|\d+)(,\d+)?$/);
        if (!match) return;
        var decimals = match[4] ? match[4].length - 1 : 0;
        var target = parseFloat(match[3].replace(/\./g, '') + (match[4] ? '.' + match[4].slice(1) : ''));
        if (!target) return;
        var negative = match[1] === '-';
        var formatter = new Intl.NumberFormat('tr-TR', {minimumFractionDigits: decimals, maximumFractionDigits: decimals});
        var started = null;
        var duration = 750;
        function frame(now) {
            if (started === null) started = now;
            var progress = Math.min((now - started) / duration, 1);
            var eased = 1 - Math.pow(1 - progress, 3);
            el.textContent = (negative ? '-' : '') + match[2] + formatter.format(target * eased);
            if (progress < 1) requestAnimationFrame(frame);
            else el.textContent = text;
        }
        requestAnimationFrame(frame);
    }
    document.querySelectorAll('.stat-strip strong, .stat-value-xl').forEach(countUp);

    // Başarı bildirimine çizilen tik ve 6 sn'lik kapanma çizgisi (üzerine gelince durur).
    function decorateAlert(alert) {
        var ok = alert.classList.contains('alert-success');
        if (ok && !alert.querySelector('.alert-check')) {
            alert.insertAdjacentHTML('afterbegin', '<svg class="alert-check" viewBox="0 0 20 20" aria-hidden="true"><circle cx="10" cy="10" r="9"/><path d="M6 10.4l2.6 2.6L14 7.6"/></svg>');
        }
        // Azaltılmış harekette çizgi anında biter; bildirim kendiliğinden kapanmaz.
        var undoSeconds = parseInt(alert.dataset.undoSeconds || '0', 10);
        if (!reduceMotion && (ok || undoSeconds || alert.classList.contains('alert-info')) && !alert.querySelector('.alert-timer')) {
            var bar = document.createElement('span');
            bar.className = 'alert-timer';
            bar.style.animationDuration = (undoSeconds || 6) + 's';
            bar.addEventListener('animationend', function() {
                if (window.bootstrap) bootstrap.Alert.getOrCreateInstance(alert).close();
                else alert.remove();
            });
            alert.appendChild(bar);
        }
    }
    document.querySelectorAll('.toast-stack > .alert').forEach(decorateAlert);

    function toast(message, category) {
        var main = document.querySelector('main');
        if (!main) return;
        var alert = document.createElement('div');
        alert.className = 'alert alert-' + (category || 'success') + ' alert-dismissible fade show';
        alert.setAttribute('role', 'status');
        alert.textContent = message;
        var close = document.createElement('button');
        close.type = 'button';
        close.className = 'btn-close';
        close.setAttribute('data-bs-dismiss', 'alert');
        close.setAttribute('aria-label', 'Bildirimi kapat');
        alert.appendChild(close);
        var stack = document.getElementById('toast-stack');
        if (stack) stack.appendChild(alert);
        else main.insertBefore(alert, main.firstChild);
        decorateAlert(alert);
    }

    window.MakroMotion = {confetti: confetti, countUp: countUp, toast: toast};

    // Sayfanın istediği kutlama: tahsilat, WhatsApp bağlantısı, toplu gönderim.
    var params = new URLSearchParams(window.location.search);
    var celebrateEl = document.querySelector('[data-celebrate]');
    if (celebrateEl && celebrateEl.dataset.celebrate) {
        setTimeout(function() {
            confetti(celebrateEl.querySelector('[data-celebrate-origin]') || celebrateEl, {coins: celebrateEl.dataset.celebrate === 'payment'});
        }, 450);
    }
    if (params.has('gonderim')) {
        var parts = params.get('gonderim').split('-');
        var sent = parseInt(parts[0], 10) || 0;
        var failed = parseInt(parts[1], 10) || 0;
        if (failed) toast(sent + ' özet gönderildi, ' + failed + ' gönderilemedi. Ayrıntılar WhatsApp sayfasında.', 'warning');
        else if (sent) {
            toast(sent + ' aylık hesap özeti WhatsApp ile gönderildi.', 'success');
            setTimeout(function() { confetti(null); }, 300);
        }
    }
    ['yeni', 'baglandi', 'gonderim'].forEach(function(key) { params.delete(key); });
    if (params.toString() !== window.location.search.replace(/^\?/, '')) {
        var clean = window.location.pathname + (params.toString() ? '?' + params.toString() : '') + window.location.hash;
        history.replaceState(history.state, '', clean);
    }

    // POST formlarında düğme "gönderiliyor" durumuna geçer; çift tıklama ikinci kaydı açmaz.
    document.addEventListener('submit', function(event) {
        var form = event.target;
        if (event.defaultPrevented || (form.method || '').toLowerCase() !== 'post' || form.target === '_blank') return;
        if (form.dataset.submitting === 'true') { event.preventDefault(); return; }
        form.dataset.submitting = 'true';
        var button = event.submitter || form.querySelector('[type="submit"]');
        if (button && button.classList.contains('btn')) button.classList.add('is-busy');
        setTimeout(function() {
            form.dataset.submitting = 'false';
            if (button) button.classList.remove('is-busy');
        }, 10000);
    });
    window.addEventListener('pageshow', function(event) {
        if (!event.persisted) return;
        document.querySelectorAll('form[data-submitting="true"]').forEach(function(form) { form.dataset.submitting = 'false'; });
        document.querySelectorAll('.btn.is-busy').forEach(function(button) { button.classList.remove('is-busy'); });
    });

});

// v7: son açılan doktor/iş ekranları kullanıcıya ve tarayıcı oturumuna aittir.
document.addEventListener('DOMContentLoaded', function () {
    var identity = document.body.dataset.userId;
    if (!identity) return;
    var key = 'makro-recent-' + identity;
    var recent = [];
    try { recent = JSON.parse(sessionStorage.getItem(key) || '[]'); } catch (_) { recent = []; }
    recent = recent.filter(function (item) { return item && typeof item.url === 'string' && /^\/parties\/(\d+|work-orders)/.test(item.url) && typeof item.label === 'string'; });
    var container = document.getElementById('cmdRecent');
    function renderRecent() {
        if (!container) return;
        container.replaceChildren();
        if (!recent.length) return;
        var caption = document.createElement('div'); caption.className = 'command-caption'; caption.textContent = 'SON AÇILANLAR'; container.appendChild(caption);
        recent.forEach(function (item) {
            var link = document.createElement('a'); link.className = 'list-group-item list-group-item-action'; link.href = item.url; link.textContent = item.label; container.appendChild(link);
        });
    }
    renderRecent();
    var resultsRoot = document.getElementById('cmdPaletteResults');
    if (resultsRoot) resultsRoot.addEventListener('makro:defaults', function () { container = document.getElementById('cmdRecent'); renderRecent(); });
    var modal = document.getElementById('commandPaletteModal');
    if (modal) modal.addEventListener('shown.bs.modal', function () { container = document.getElementById('cmdRecent'); renderRecent(); });
    if (/^\/parties\/(\d+|work-orders)/.test(location.pathname)) {
        var heading = document.querySelector('h1');
        var current = {url: location.pathname + location.search, label: heading ? heading.textContent.trim() : 'İş emirleri'};
        recent = [current].concat(recent.filter(function (item) { return item.url.split("?")[0] !== current.url.split("?")[0]; })).slice(0, 6);
        try { sessionStorage.setItem(key, JSON.stringify(recent)); } catch (_) {}
    }
    document.addEventListener('keydown', function (event) {
        if (!event.altKey || event.key !== 'Enter') return;
        var action = modal && modal.classList.contains('show') ? modal.querySelector('a[href*="/payments/collect?party_id="]') : document.querySelector('[data-quick-collect]');
        if (action) { event.preventDefault(); action.click(); }
    });
});

// Bildirim panelinde okundu durumu; sayfadaki bütün ziller birlikte güncellenir.
document.addEventListener('submit', async function (event) {
    var form = event.target.closest('[data-notification-read]');
    if (!form) return;
    event.preventDefault();
    var button = form.querySelector('button');
    if (button.disabled) return;
    button.disabled = true;
    var feedback = form.closest('[data-notification-dock]').querySelector('[data-notification-feedback]');
    try {
        var response = await fetch(form.action, {
            method: 'POST', body: new FormData(form), headers: {Accept: 'application/json'}
        });
        if (!response.ok || !(response.headers.get('content-type') || '').includes('application/json')) {
            throw new Error('Bildirim güncellenemedi');
        }
        var result = await response.json();
        document.querySelectorAll('[data-notification-id="' + result.id + '"]').forEach(function (row) {
            var item = row.querySelector('.notification-dock-item');
            var readButton = row.querySelector('.notification-read-toggle');
            var label = (result.is_read ? 'Okunmadı' : 'Okundu') + ' işaretle';
            item.classList.toggle('is-unread', !result.is_read);
            row.querySelector('[name="unread"]').value = result.is_read ? '1' : '0';
            readButton.title = label;
            readButton.setAttribute('aria-label', label + ': ' + row.querySelector('.notification-dock-text').textContent);
            readButton.querySelector('i').className = 'bi ' + (result.is_read ? 'bi-envelope-open' : 'bi-check2');
        });
        document.body.dataset.notificationCount = String(result.count);
        document.querySelectorAll('[data-notification-dock]').forEach(function (dock) {
            var toggle = dock.querySelector('.notification-dock-toggle');
            toggle.classList.toggle('has-unread', result.count > 0);
            toggle.setAttribute('aria-label', 'Bildirimler, ' + (result.count ? result.count + ' okunmamış' : 'yeni bildirim yok'));
            ['notification-dock-badge', 'notification-tab-badge'].forEach(function (className) {
                var badge = dock.querySelector('.' + className);
                if (!badge && result.count) {
                    badge = document.createElement('span');
                    badge.className = className;
                    if (className === 'notification-dock-badge') badge.setAttribute('aria-hidden', 'true');
                    (className === 'notification-dock-badge' ? toggle : dock.querySelector('.notification-tab-btn')).appendChild(badge);
                }
                if (badge) { badge.textContent = result.count; badge.hidden = !result.count; }
            });
        });
        feedback.classList.add('visually-hidden');
        feedback.textContent = result.is_read ? 'Bildirim okundu işaretlendi.' : 'Bildirim okunmadı işaretlendi.';
    } catch (_) {
        feedback.classList.remove('visually-hidden');
        feedback.textContent = 'Bildirim güncellenemedi. Yeniden deneyin.';
    } finally { button.disabled = false; }
});

// v7 gezinme tercihleri; daraltma yalnız masaüstü kabuğunu etkiler.
document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('[data-nav-group]').forEach(function (group) {
        var key = 'makro-nav-' + group.dataset.navGroup;
        try { if (localStorage.getItem(key) !== null) group.open = localStorage.getItem(key) === 'true'; } catch (_) {}
        group.querySelector('summary').addEventListener('click', function (event) {
            event.preventDefault();
            group.open = !group.open;
            try { localStorage.setItem(key, String(group.open)); } catch (_) {}
        });
    });

});

// WhatsApp: "Otomatik gönderim" kartına tıklayınca anahtarı çevir.
document.addEventListener('click', function (event) {
    var cell = event.target.closest('.stat-cell[data-toggle-switch]');
    if (!cell) return;
    var toggle = document.getElementById(cell.dataset.toggleSwitch);
    if (toggle) { toggle.click(); }
});

// Bildirim sesi: yalnız okunmamış sayısı arttığında bir kez çalar (her sayfa açılışında değil).
document.addEventListener('DOMContentLoaded', function () {
    var count = parseInt(document.body.dataset.notificationCount || '0', 10);
    var key = 'makro-notification-heard-' + (document.body.dataset.userId || '');
    var heard = 0;
    try { heard = parseInt(localStorage.getItem(key) || '0', 10) || 0; localStorage.setItem(key, String(count)); } catch (_) { return; }
    if (count <= heard || !window.AudioContext || document.body.dataset.notificationSound === 'off') return;
    try {
        var ctx = new AudioContext();
        var play = function (freq, delay) {
            var osc = ctx.createOscillator();
            var gain = ctx.createGain();
            osc.type = 'sine';
            osc.frequency.value = freq;
            gain.gain.setValueAtTime(0, ctx.currentTime + delay);
            gain.gain.linearRampToValueAtTime(0.12, ctx.currentTime + delay + 0.02);
            gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + delay + 0.4);
            osc.connect(gain).connect(ctx.destination);
            osc.start(ctx.currentTime + delay);
            osc.stop(ctx.currentTime + delay + 0.45);
        };
        play(880, 0);
        play(1320, 0.18);
    } catch (_) {}
});

// Ortak tablolar: sütun tercihleri, erişilebilir satır seçimi ve toplu çubuk.
document.addEventListener('DOMContentLoaded', function () {
    function initializeTables() {
        document.querySelectorAll('[data-table]:not([data-table-ready])').forEach(function (root) {
            root.dataset.tableReady = 'true';
            var key = 'makro-columns-' + root.dataset.table;
            var hidden = [];
            try { hidden = JSON.parse(localStorage.getItem(key) || '[]'); } catch (_) {}
            if (!Array.isArray(hidden)) hidden = [];
            root.querySelectorAll('[data-column-toggle]').forEach(function (toggle) {
                function apply() {
                    root.querySelectorAll('[data-column]').forEach(function (cell) { if (cell.dataset.column === toggle.dataset.columnToggle) cell.hidden = !toggle.checked; });
                }
                toggle.checked = toggle.disabled || !hidden.includes(toggle.dataset.columnToggle);
                apply();
                toggle.addEventListener('change', function () {
                    apply();
                    var disabled = Array.from(root.querySelectorAll('[data-column-toggle]:not(:checked)')).map(function (item) { return item.dataset.columnToggle; });
                    try { localStorage.setItem(key, JSON.stringify(disabled)); } catch (_) {}
                });
            });
            var all = root.querySelector('[data-select-all]');
            var boxes = Array.from(root.querySelectorAll('[data-row-select]:not(:disabled)'));
            var bar = root.querySelector('[data-bulk-bar]');
            var submit = root.querySelector('[data-bulk-submit]');
            var form = submit && document.getElementById(submit.getAttribute('form'));
            if (form && form.dataset.bulkLabel) submit.textContent = form.dataset.bulkLabel;
            function update() {
                var selected = boxes.filter(function (box) { box.closest('tr').classList.toggle('is-selected', box.checked); return box.checked; });
                root.querySelector('[data-bulk-count]').textContent = selected.length + ' satır seçildi';
                // Çubuk ilk seçimde canlanır; düğme her durumda boş gönderimi engeller.
                bar.hidden = selected.length === 0;
                bar.classList.toggle('has-selection', selected.length > 0);
                submit.disabled = !selected.length;
                all.checked = boxes.length > 0 && selected.length === boxes.length;
                all.indeterminate = selected.length > 0 && selected.length < boxes.length;
            }
            all.addEventListener('change', function () { boxes.forEach(function (box) { box.checked = all.checked; }); update(); });
            boxes.forEach(function (box) { box.addEventListener('change', update); });
            root.querySelector('[data-clear-selection]').addEventListener('click', function () { boxes.forEach(function (box) { box.checked = false; }); update(); });
            update();
        });
    }
    initializeTables();
    var results = document.getElementById('parties-results');
    if (results) new MutationObserver(initializeTables).observe(results, {childList: true});
});

// Kullanım sayacı: arayüz olayları (yalnız olay adı gönderilir, içerik gönderilmez).
(function () {
    function track(name) {
        var token = document.querySelector('meta[name="csrf-token"]');
        if (!token || !document.body.dataset.userId) return;
        try {
            fetch('/settings/kullanim/olay', {
                method: 'POST', keepalive: true, credentials: 'same-origin',
                headers: {'Content-Type': 'application/json', 'X-CSRFToken': token.content},
                body: JSON.stringify({event: name})
            }).catch(function () {});
        } catch (_) {}
    }
    document.addEventListener('shown.bs.modal', function (event) {
        if (event.target.id === 'commandPaletteModal') track('ui:palette');
        if (event.target.id === 'shortcutsModal') track('ui:shortcuts-help');
    });
    document.addEventListener('shown.bs.dropdown', function (event) {
        if (event.target.closest('[data-notification-dock]')) track('ui:notifications');
    });
    document.addEventListener('click', function (event) {
        if (event.target.closest('.theme-toggle')) track('ui:theme');
    });
    document.addEventListener('change', function (event) {
        if (event.target.matches('[data-column-toggle]')) track('ui:columns');
    });
    document.addEventListener('keydown', function (event) {
        var alt = event.altKey && ['KeyT', 'KeyK', 'KeyN', 'Enter'].indexOf(event.code) !== -1;
        var save = (event.metaKey || event.ctrlKey) && event.key === 'Enter';
        if (alt || save) track('ui:shortcut');
    });
})();

// Sayfalar arası geçiş: hızlı yönlendirmede iptal edilen geçiş konsola hata düşürmesin.
['pageswap', 'pagereveal'].forEach(function (type) {
    window.addEventListener(type, function (event) {
        var transition = event.viewTransition;
        if (!transition) return;
        ['ready', 'finished', 'updateCallbackDone'].forEach(function (key) {
            if (transition[key]) transition[key].catch(function () {});
        });
    });
});
