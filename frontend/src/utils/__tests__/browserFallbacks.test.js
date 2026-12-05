import { describe, it, expect, vi, afterEach } from 'vitest';
import { generateUuid } from '../uuid';
import { copyText } from '../clipboard';

const UUID_V4_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

describe('HTTP-safe browser utilities', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  describe('generateUuid', () => {
    it('uses crypto.randomUUID when available and returns a valid unique v4 UUID', () => {
      const a = generateUuid();
      const b = generateUuid();
      expect(a).toMatch(UUID_V4_PATTERN);
      expect(b).toMatch(UUID_V4_PATTERN);
      expect(a).not.toBe(b);
    });

    it('falls back to crypto.getRandomValues on non-secure HTTP when crypto.randomUUID is unavailable', () => {
      const getRandomValues = vi.fn((arr) => {
        for (let i = 0; i < arr.length; i += 1) {
          arr[i] = (i * 17 + 5) & 0xff;
        }
        return arr;
      });
      vi.stubGlobal('crypto', { getRandomValues });

      const first = generateUuid();
      expect(getRandomValues).toHaveBeenCalledTimes(1);
      expect(first).toMatch(UUID_V4_PATTERN);

      const second = generateUuid();
      expect(second).toMatch(UUID_V4_PATTERN);
    });
  });

  describe('copyText', () => {
    it('uses navigator.clipboard.writeText when available', async () => {
      const writeText = vi.fn().mockResolvedValue(undefined);
      vi.stubGlobal('navigator', { clipboard: { writeText } });

      const ok = await copyText('secret-value');
      expect(ok).toBe(true);
      expect(writeText).toHaveBeenCalledWith('secret-value');
    });

    it('falls back to hidden textarea and document.execCommand("copy") when navigator.clipboard is missing (plain HTTP)', async () => {
      vi.stubGlobal('navigator', {});
      const execCommand = vi.fn().mockReturnValue(true);
      document.execCommand = execCommand;

      const ok = await copyText('http-secret-123');
      expect(ok).toBe(true);
      expect(execCommand).toHaveBeenCalledWith('copy');
      expect(document.querySelector('textarea')).toBeNull();
    });

    it('falls back to execCommand when navigator.clipboard.writeText throws', async () => {
      vi.stubGlobal('navigator', {
        clipboard: { writeText: vi.fn().mockRejectedValue(new Error('NotAllowedError')) },
      });
      const execCommand = vi.fn().mockReturnValue(true);
      document.execCommand = execCommand;

      const ok = await copyText('fallback-secret');
      expect(ok).toBe(true);
      expect(execCommand).toHaveBeenCalledWith('copy');
    });
  });
});
