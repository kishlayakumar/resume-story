'use client';

import { useRef, useState } from 'react';
import { SpinnerGap, UploadSimple } from '@phosphor-icons/react';
import { Button, type ButtonProps } from '@/components/ui/button';
import { MASTER_CV_FILE_TYPES, uploadMasterCv, type MasterCvUploadResult } from '@/lib/api/profile';
import { useTranslations } from '@/lib/i18n';

/**
 * The button that takes a master CV file (PDF, DOCX, Markdown or text) and stores it.
 * It works with no AI: the file's text becomes the master CV at once.
 */
export function MasterCvUpload({
  label,
  variant = 'default',
  size,
  onUploaded,
  onError,
}: {
  label: string;
  variant?: ButtonProps['variant'];
  size?: ButtonProps['size'];
  onUploaded: (result: MasterCvUploadResult) => void;
  /** Receives the server's reason, which is written for the user. */
  onError: (message: string) => void;
}) {
  const { t } = useTranslations();
  const inputRef = useRef<HTMLInputElement>(null);
  const [uploading, setUploading] = useState(false);

  const upload = async (file: File | undefined) => {
    if (!file || uploading) return;
    setUploading(true);
    try {
      onUploaded(await uploadMasterCv(file));
    } catch (err) {
      onError(err instanceof Error && err.message ? err.message : t('career.document.failed'));
    } finally {
      setUploading(false);
      if (inputRef.current) inputRef.current.value = '';
    }
  };

  return (
    <>
      <input
        ref={inputRef}
        type="file"
        accept={MASTER_CV_FILE_TYPES}
        className="sr-only"
        tabIndex={-1}
        aria-label={label}
        onChange={(e) => void upload(e.target.files?.[0])}
      />
      <Button
        type="button"
        variant={variant}
        size={size}
        disabled={uploading}
        onClick={() => inputRef.current?.click()}
      >
        {uploading ? (
          <SpinnerGap aria-hidden="true" className="animate-spin" />
        ) : (
          <UploadSimple aria-hidden="true" />
        )}
        {uploading ? t('career.document.uploading') : label}
      </Button>
    </>
  );
}
