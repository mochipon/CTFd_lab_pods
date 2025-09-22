CTFd.plugin.run((_CTFd) => {
  const $ = _CTFd.lib.$;

  // --- i18n dictionary ------------------------------------------------------
  const translations = {
    en: {
      pod_header: 'Pod Information',
      pod_team_missing: 'You are not part of a team. Join a team to view lab pod details.',
      pod_unassigned: 'No pod has been assigned to your team yet. Please check back later.',
      pod_information_missing: 'No pod information has been published yet.'
    },
    ja: {
      pod_header: 'あなたに割り当てられている Pod について',
      pod_team_missing: 'あなたはチームに参加していません。Pod の情報を確認するには、まずチームに参加してください。',
      pod_unassigned: 'あなたのチームには Pod が割り当てられていません。時間を置いて再度確認してください。',
      pod_information_missing: 'Pod に関する情報は公開されていません。'
    }
  };

  // --- language helpers -----------------------------------------------------
  const SUPPORTED = new Set(Object.keys(translations));
  let selectedLang = null; // user override if set via setLanguage()

  const normalizeLang = (lang) => {
    if (!lang) return 'en';
    const short = lang.toLowerCase().split('-')[0]; // e.g., "ja-JP" -> "ja"
    return SUPPORTED.has(short) ? short : 'en';
  };

  const detectLanguage = () => {
    if (typeof ctxLocale !== 'undefined'){
      return normalizeLang(ctxLocale);
    } else if (navigator.language) {
      return normalizeLang(navigator.language);
    }

    console.log('Defaulting to browser language detection');
    return 'en';
  };

  const getLang = () => normalizeLang(selectedLang || detectLanguage());

  const t = (key, lang = getLang()) =>
    translations[lang]?.[key] ?? translations.en?.[key] ?? key;

  // --- DOM application ------------------------------------------------------
  const applyTranslations = (lang = getLang()) => {
    console.log(`Applying Lab Pods translations for lang=${lang}`);
    const dict = translations[lang] || translations.en;
    console.log(dict);

    $('[data-i18n]').each((_, el) => {
      const key = el.getAttribute('data-i18n');
      console.log(`Translating key=${key}`);
      if (key) el.textContent = t(key, lang);
    });
  };

  // --- public API -----------------------------------------------------------
  window.LabPods = Object.assign(window.LabPods || {}, {
    translate: (key, lang) => t(key, lang),
    applyTranslations: (lang) => applyTranslations(lang),
    setLanguage: (lang) => {
      selectedLang = normalizeLang(lang);
      applyTranslations(selectedLang);
    },
    getLanguage: () => getLang()
  });

  // --- init on DOM ready ----------------------------------------------------
  $(function () {
    applyTranslations();
  });
});
