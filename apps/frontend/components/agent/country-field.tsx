'use client';

import { useEffect, useState } from 'react';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { fetchCountries, matchCountry, type CountryGuide } from '@/lib/api/answers';
import { useTranslations } from '@/lib/i18n';

/** The countries with resume conventions on file; empty until loaded or when `enabled` is false. */
export function useCountries(enabled: boolean): CountryGuide[] {
  const [countries, setCountries] = useState<CountryGuide[]>([]);
  useEffect(() => {
    if (!enabled) return;
    let current = true;
    fetchCountries()
      .then((list) => {
        if (current) setCountries(list);
      })
      // The field still takes any country typed by hand; only the suggestions are missing.
      .catch((err) => console.error('Failed to load countries:', err));
    return () => {
      current = false;
    };
  }, [enabled]);
  return countries;
}

/** Where the user is applying. Suggests the countries on file and accepts any other. */
export function CountryField({
  countries,
  value,
  onChange,
}: {
  countries: CountryGuide[];
  value: string;
  onChange: (value: string) => void;
}) {
  const { t } = useTranslations();
  return (
    <div className="space-y-1">
      <Label htmlFor="job-country">{t('tailor.countryLabel')}</Label>
      <p id="job-country-hint" className="text-sm text-ink-soft">
        {t('tailor.countryHint')}
      </p>
      <Input
        id="job-country"
        list="job-country-options"
        aria-describedby="job-country-hint"
        placeholder={t('tailor.countryPlaceholder')}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        autoComplete="off"
      />
      <datalist id="job-country-options">
        {countries.map((country) => (
          <option key={country.code} value={country.name} />
        ))}
      </datalist>
    </div>
  );
}

/** What a recruiter in the chosen country expects, so the user sees what the agent will follow. */
export function CountryGuidePanel({
  countries,
  value,
}: {
  countries: CountryGuide[];
  value: string;
}) {
  const { t } = useTranslations();
  if (!value.trim() || countries.length === 0) return null;
  const guide = matchCountry(countries, value);
  if (!guide) {
    return <p className="text-sm text-ink-soft">{t('tailor.countryGuide.unknown')}</p>;
  }
  const rows: [string, string][] = [
    [t('tailor.countryGuide.document'), guide.document_name],
    [
      t('tailor.countryGuide.length'),
      t('tailor.countryGuide.lengthValue', {
        pages: guide.max_pages,
        paper: t(`tailor.countryGuide.paper.${guide.page_size}`),
      }),
    ],
    [t('tailor.countryGuide.photo'), t(`tailor.countryGuide.photoValues.${guide.photo}`)],
    [t('tailor.countryGuide.language'), guide.language],
    [t('tailor.countryGuide.personal'), guide.personal_details],
    [t('tailor.countryGuide.salary'), guide.salary],
    [t('tailor.countryGuide.workAuthorization'), guide.work_authorization],
  ];
  return (
    <section
      aria-labelledby="country-guide-title"
      className="border border-ink bg-white p-4 rounded-lg shadow-sw-nested"
    >
      <h2 id="country-guide-title" className="font-mono text-xs font-bold text-ink">
        {t('tailor.countryGuide.title', { country: guide.name })}
      </h2>
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2">
        {rows.map(([label, text]) => (
          <div key={label}>
            <dt className="font-mono text-xs font-bold text-steel">{label}</dt>
            <dd className="mt-1 text-sm text-ink-soft">{text}</dd>
          </div>
        ))}
      </dl>
      {guide.notes.length > 0 && (
        <ul className="mt-3 list-disc space-y-1 pl-4 text-sm text-ink-soft">
          {guide.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
