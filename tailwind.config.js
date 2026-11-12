/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', 'sans-serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'monospace'],
        serif: ['"Source Serif 4"', 'Georgia', 'serif'],
      },
      fontSize: {
        '2xs': ['10.5px', { lineHeight: '14px' }],
        xs: ['11.5px', { lineHeight: '16px' }],
        sm: ['12.5px', { lineHeight: '18px' }],
        base: ['13.5px', { lineHeight: '20px' }],
      },
      colors: {
        navy: {
          950: '#081120',
          900: '#0B1528',
          850: '#101C33',
          800: '#15233E',
          700: '#1E2F4F',
          600: '#2B3F63',
          500: '#4A5D80',
          400: '#7486A6',
          300: '#A3B0C6',
        },
        ink: {
          900: '#111827',
          800: '#1F2937',
          700: '#374151',
          600: '#4B5563',
          500: '#6B7280',
          400: '#9CA3AF',
          300: '#D1D5DB',
        },
        canvas: '#F5F6F8',
        // Meridian Intelligence Studio: warm research-paper neutrals for the Launchpad and Library.
        paper: { DEFAULT: '#F7F4EE', deep: '#EFEAE1', line: '#E4DDD1', ink: '#6B6457' },
        line: { DEFAULT: '#E4E7EC', strong: '#D3D8E0', soft: '#EEF0F3' },
        accent: {
          50: '#ECF7F5',
          100: '#D2EEEA',
          200: '#A6DDD5',
          400: '#2BB3A3',
          500: '#14917F',
          600: '#0F7A6B',
          700: '#0C6156',
        },
        signal: {
          indigo: '#4F5BD5',
          amber: '#B97E12',
          rose: '#C2547A',
        },
      },
      boxShadow: {
        panel: '0 1px 2px rgba(16,24,40,0.04), 0 0 0 1px rgba(16,24,40,0.02)',
        pop: '0 12px 32px -8px rgba(11,21,40,0.18), 0 2px 6px rgba(11,21,40,0.06)',
      },
      keyframes: {
        'fade-in': { from: { opacity: 0, transform: 'translateY(2px)' }, to: { opacity: 1, transform: 'none' } },
        shimmer: { '0%': { backgroundPosition: '-200% 0' }, '100%': { backgroundPosition: '200% 0' } },
        pulseDot: { '0%,100%': { opacity: 1 }, '50%': { opacity: 0.35 } },
        'drawer-in': { from: { opacity: 0, transform: 'translateX(16px)' }, to: { opacity: 1, transform: 'none' } },
        'rise-in': { from: { opacity: 0, transform: 'translateY(6px)' }, to: { opacity: 1, transform: 'none' } },
        indeterminate: { '0%': { transform: 'translateX(-100%)' }, '100%': { transform: 'translateX(250%)' } },
      },
      animation: {
        'fade-in': 'fade-in 180ms ease-out',
        shimmer: 'shimmer 1.6s linear infinite',
        'pulse-dot': 'pulseDot 1.6s ease-in-out infinite',
        'drawer-in': 'drawer-in 200ms cubic-bezier(0.2,0.8,0.2,1)',
        'rise-in': 'rise-in 320ms cubic-bezier(0.2,0.8,0.2,1) both',
        indeterminate: 'indeterminate 1.8s cubic-bezier(0.4,0,0.2,1) infinite',
      },
    },
  },
  plugins: [],
}
