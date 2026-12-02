export type Lang = 'en' | 'hi' | 'kn' | 'ta';

export const LANG_LABELS: Record<Lang, string> = {
  en: 'English',
  hi: 'हिन्दी',
  kn: 'ಕನ್ನಡ',
  ta: 'தமிழ்',
};

const STRINGS: Record<Lang, Record<string, string>> = {
  en: {
    home: 'Home',
    report: 'Report',
    track: 'Track report',
    resources: 'Resources',
    not_emergency: 'Not an emergency service:',
    emergency_detail: 'If you are in immediate danger, call 112 or 181 (Women Helpline) or your local emergency number.',
    hero_title: "You're in control.",
    hero_sub: 'Report an incident privately and securely. Share only what you feel safe sharing — you can report anonymously.',
    report_cta: 'Report an Incident',
    track_cta: 'Track Existing Report',
    privacy_terms: 'Privacy & Terms',
    disguise: 'Disguise view',
  },
  hi: {
    home: 'होम',
    report: 'रिपोर्ट करें',
    track: 'रिपोर्ट ट्रैक करें',
    resources: 'सहायता',
    not_emergency: 'यह आपातकालीन सेवा नहीं है:',
    emergency_detail: 'तुरंत खतरे में होने पर 112 या 181 (महिला हेल्पलाइन) पर कॉल करें।',
    hero_title: 'नियंत्रण आपके हाथ में है।',
    hero_sub: 'सुरक्षित और गोपनीय रूप से घटना की रिपोर्ट करें। आप गुमनाम भी रह सकती हैं।',
    report_cta: 'घटना की रिपोर्ट करें',
    track_cta: 'रिपोर्ट की स्थिति देखें',
    privacy_terms: 'गोपनीयता और शर्तें',
    disguise: 'छद्म दृश्य',
  },
  kn: {
    home: 'ಮುಖಪುಟ',
    report: 'ವರದಿ ಮಾಡಿ',
    track: 'ವರದಿ ಟ್ರ್ಯಾಕ್',
    resources: 'ಸಹಾಯವಾಣಿ',
    not_emergency: 'ಇದು ತುರ್ತು ಸೇವೆಯಲ್ಲ:',
    emergency_detail: 'ತಕ್ಷಣದ ಅಪಾಯದಲ್ಲಿದ್ದರೆ 112 ಅಥವಾ 181 (ಮಹಿಳಾ ಸಹಾಯವಾಣಿ) ಗೆ ಕರೆ ಮಾಡಿ.',
    hero_title: 'ನಿಯಂತ್ರಣ ನಿಮ್ಮ ಕೈಯಲ್ಲಿದೆ.',
    hero_sub: 'ಖಾಸಗಿಯಾಗಿ ಮತ್ತು ಸುರಕ್ಷಿತವಾಗಿ ವರದಿ ಮಾಡಿ. ನೀವು ಅನಾಮಧೇಯರಾಗಿರಬಹುದು.',
    report_cta: 'ಘಟನೆ ವರದಿ ಮಾಡಿ',
    track_cta: 'ವರದಿ ಸ್ಥಿತಿ ನೋಡಿ',
    privacy_terms: 'ಗೌಪ್ಯತೆ ಮತ್ತು ನಿಯಮಗಳು',
    disguise: 'ಮರೆಮಾಚು ನೋಟ',
  },
  ta: {
    home: 'முகப்பு',
    report: 'புகார் செய்',
    track: 'நிலையைப் பார்',
    resources: 'உதவி எண்கள்',
    not_emergency: 'இது அவசர சேவை அல்ல:',
    emergency_detail: 'உடனடி ஆபத்தில் இருந்தால் 112 அல்லது 181 (பெண்கள் உதவி எண்) அழைக்கவும்.',
    hero_title: 'கட்டுப்பாடு உங்கள் கையில்.',
    hero_sub: 'தனிப்பட்ட முறையில் பாதுகாப்பாக புகார் அளிக்கவும். பெயர் குறிப்பிடாமல் தெரிவிக்கலாம்.',
    report_cta: 'புகார் அளிக்கவும்',
    track_cta: 'புகார் நிலையைப் பார்',
    privacy_terms: 'தனியுரிமை & விதிமுறைகள்',
    disguise: 'மறைப்பு காட்சி',
  },
};

export function t(lang: Lang, key: string): string {
  return STRINGS[lang]?.[key] ?? STRINGS.en[key] ?? key;
}
