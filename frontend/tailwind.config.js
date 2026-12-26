/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        // Exact requested palette
        canvas: '#FFFFFF',
        surface: '#FFFFFF',
        card: '#F4F6F8',
        borderline: '#E3EAED',
        ink: '#242424',
        muted: '#5C7C89',
        tealbrand: {
          DEFAULT: '#1F4959',
          hover: '#173A47',
          soft: '#EEF4F6',
          border: '#C5D6DC',
        },
        deepnavy: {
          DEFAULT: '#001625',
          light: '#0B2738',
        },
        // Map legacy `navy-*` scale consistently onto deep navy / teal / slate-blue
        navy: {
          50: '#EEF4F6',
          100: '#E1EBEF',
          200: '#C5D6DC',
          600: '#5C7C89',
          700: '#1F4959',
          800: '#1F4959',
          900: '#001625',
          950: '#00101B',
        },
      },
      fontFamily: {
        sans: ['Inter', 'ui-sans-serif', 'system-ui', '-apple-system', 'Segoe UI', 'Roboto', 'sans-serif'],
      },
    },
  },
  plugins: [],
}
