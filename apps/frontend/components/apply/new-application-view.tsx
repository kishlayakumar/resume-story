'use client';

import React, { useEffect, useState } from 'react';
import { useRouter } from 'next/navigation';
import { ArrowRight, LinkSimple, SpinnerGap } from '@phosphor-icons/react';
import { CountryField, CountryGuidePanel, useCountries } from '@/components/agent/country-field';
import { SectionNav } from '@/components/common/section-nav';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { PageFrame } from '@/components/ui/page-frame';
import { PageHeader } from '@/components/ui/page-header';
import { Textarea } from '@/components/ui/textarea';
import { fetchAgentState, type AgentState } from '@/lib/api/agent';
import { createApplication, fetchJobPosting } from '@/lib/api/tracker';
import { useStatusCache } from '@/lib/context/status-cache';
import { useTranslations } from '@/lib/i18n';

/** The backend's cap on a job posting. */
const MAX_POSTING_CHARACTERS = 100_000;

/**
 * Start an application: the posting (pasted, or read from its link) and the country the
 * user is applying in. Saving it puts the job on the board in Saved and opens its page.
 * With the app's own model the fit is shown there before anything is written; in agent
 * mode the saved posting goes to the user's agent, which writes the whole application.
 * The button says which: "save and prepare" when somebody will start on it at once (an
 * agent session that is listening, or the Claude Code the app starts itself, so no
 * session has to be open), and plain "save" when it will wait.
 */
export function NewApplicationView() {
  const { t } = useTranslations();
  const router = useRouter();
  const { status: systemStatus, isLoading: statusLoading } = useStatusCache();
  const agentMode = !statusLoading && Boolean(systemStatus?.agent_mode);
  const countries = useCountries(true);
  // Undefined while it loads; null when it could not be loaded.
  const [agent, setAgent] = useState<AgentState | null | undefined>(undefined);
  useEffect(() => {
    if (!agentMode) return;
    let current = true;
    fetchAgentState()
      .then((state) => {
        if (current) setAgent(state);
      })
      .catch(() => {
        // Unknown: the button stays a plain save, and the application's page says more.
        if (current) setAgent(null);
      });
    return () => {
      current = false;
    };
  }, [agentMode]);
  const agentLoading = agentMode && agent === undefined;
  const startsAtOnce =
    agentMode && Boolean(agent && (agent.listening || (agent.available && agent.auto_start)));
  const [link, setLink] = useState('');
  const [sourceUrl, setSourceUrl] = useState('');
  const [posting, setPosting] = useState('');
  const [role, setRole] = useState('');
  const [company, setCompany] = useState('');
  const [country, setCountry] = useState('');
  const [location, setLocation] = useState('');
  const [reading, setReading] = useState(false);
  const [readError, setReadError] = useState<string | null>(null);
  const [readNote, setReadNote] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState<string | null>(null);

  const readLink = async () => {
    const url = link.trim();
    if (!url || reading) return;
    setReading(true);
    setReadError(null);
    setReadNote(null);
    try {
      const found = await fetchJobPosting(url);
      setPosting(found.content);
      setSourceUrl(found.url);
      // Fill only what the user has not typed themselves.
      setRole((current) => current || found.role || '');
      setCompany((current) => current || found.company || '');
      setCountry((current) => current || found.country || '');
      setLocation((current) => current || found.location || '');
      setReadNote(t('apply.linkRead', { count: found.content.length }));
    } catch (err) {
      // The server writes these messages for the user ("That site refused...").
      setReadError(err instanceof Error && err.message ? err.message : t('apply.linkFailed'));
    } finally {
      setReading(false);
    }
  };

  const save = async (event: React.FormEvent) => {
    event.preventDefault();
    const text = posting.trim();
    if (!text || saving) return;
    setSaving(true);
    setSaveError(null);
    try {
      const card = await createApplication({
        job_description: text,
        status: 'saved',
        role: role.trim() || undefined,
        company: company.trim() || undefined,
        country: country.trim() || undefined,
        location: location.trim() || undefined,
        // Kept only while the text is still the one read from that link.
        source_url: sourceUrl || undefined,
      });
      router.push(`/applications/${card.application_id}`);
    } catch (err) {
      setSaveError(err instanceof Error && err.message ? err.message : t('apply.saveFailed'));
      setSaving(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter') e.stopPropagation();
  };

  const tooLong = posting.length > MAX_POSTING_CHARACTERS;

  return (
    <PageFrame width="narrow">
      <PageHeader>
        <SectionNav current="applications" />
        <PageHeader.Title>{t('apply.title')}</PageHeader.Title>
        <PageHeader.Subtitle>
          {t(agentMode ? 'apply.subtitleAgent' : 'apply.subtitle')}
        </PageHeader.Subtitle>
      </PageHeader>

      <form onSubmit={(event) => void save(event)} className="space-y-8 px-4 py-8 md:p-12">
        <div className="space-y-1">
          <Label htmlFor="apply-link">{t('apply.linkLabel')}</Label>
          <p id="apply-link-hint" className="text-sm text-ink-soft">
            {t('apply.linkHint')}
          </p>
          <div className="flex flex-wrap gap-3">
            <Input
              id="apply-link"
              type="text"
              inputMode="url"
              autoComplete="off"
              aria-describedby="apply-link-hint"
              placeholder="https://"
              value={link}
              onChange={(e) => setLink(e.target.value)}
              onKeyDown={(e) => {
                // Enter in the link field reads the link; it must not save the form.
                if (e.key === 'Enter') {
                  e.preventDefault();
                  void readLink();
                }
              }}
              className="min-w-0 flex-1"
            />
            <Button
              type="button"
              variant="outline"
              onClick={() => void readLink()}
              disabled={!link.trim() || reading}
            >
              {reading ? (
                <SpinnerGap aria-hidden="true" className="animate-spin" />
              ) : (
                <LinkSimple aria-hidden="true" />
              )}
              {reading ? t('apply.linkReading') : t('apply.linkRead_action')}
            </Button>
          </div>
          {readError && (
            <Alert tone="warning" className="mt-3">
              {readError}
            </Alert>
          )}
          {readNote && (
            <p role="status" className="mt-2 text-sm text-ink-soft">
              {readNote}
            </p>
          )}
        </div>

        <div className="space-y-1">
          <Label htmlFor="apply-posting">{t('apply.postingLabel')}</Label>
          <p id="apply-posting-hint" className="text-sm text-ink-soft">
            {t('apply.postingHint')}
          </p>
          <Textarea
            id="apply-posting"
            aria-describedby="apply-posting-hint"
            aria-invalid={tooLong || undefined}
            value={posting}
            onChange={(e) => {
              setPosting(e.target.value);
              // Edited text may no longer be what the link shows.
              if (sourceUrl && e.target.value.trim() === '') setSourceUrl('');
            }}
            onKeyDown={handleKeyDown}
            placeholder={t('apply.postingPlaceholder')}
            rows={12}
            className="max-h-[32rem] min-h-48 [field-sizing:content]"
          />
          <p className="font-sans text-xs tabular-nums text-steel">
            {t('tailor.charactersCount', { count: posting.length })}
          </p>
          {tooLong && <Alert tone="error">{t('apply.tooLong')}</Alert>}
        </div>

        <div className="grid gap-6 sm:grid-cols-2">
          <div className="space-y-1">
            <Label htmlFor="apply-role">{t('apply.roleLabel')}</Label>
            <Input id="apply-role" value={role} onChange={(e) => setRole(e.target.value)} />
          </div>
          <div className="space-y-1">
            <Label htmlFor="apply-company">{t('apply.companyLabel')}</Label>
            <Input
              id="apply-company"
              value={company}
              onChange={(e) => setCompany(e.target.value)}
            />
          </div>
        </div>
        <p className="-mt-4 text-sm text-ink-soft">{t('apply.optionalHint')}</p>

        <div className="grid gap-6 sm:grid-cols-2">
          <CountryField countries={countries} value={country} onChange={setCountry} />
          <div className="space-y-1">
            <Label htmlFor="apply-location">{t('apply.locationLabel')}</Label>
            <p className="text-sm text-ink-soft">{t('apply.locationHint')}</p>
            <Input
              id="apply-location"
              value={location}
              onChange={(e) => setLocation(e.target.value)}
            />
          </div>
        </div>
        <CountryGuidePanel countries={countries} value={country} />

        {saveError && <Alert tone="error">{saveError}</Alert>}
        <div className="flex flex-wrap items-center gap-4">
          <Button type="submit" size="lg" disabled={!posting.trim() || tooLong || saving}>
            {saving ? (
              <SpinnerGap aria-hidden="true" className="animate-spin" />
            ) : (
              <ArrowRight aria-hidden="true" />
            )}
            {t(startsAtOnce ? 'apply.saveAndPrepare' : 'apply.save')}
          </Button>
          {!agentLoading && (
            <p className="max-w-[45ch] text-sm text-ink-soft">
              {t(
                startsAtOnce
                  ? 'apply.saveHintAgent'
                  : agentMode
                    ? 'apply.saveHintQueued'
                    : 'apply.saveHint'
              )}
            </p>
          )}
        </div>
      </form>
    </PageFrame>
  );
}
