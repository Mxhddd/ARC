const defaultTheme = require('tailwindcss/defaultTheme');

module.exports = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      fontFamily: {
        sans: ['Inter', ...defaultTheme.fontFamily.sans],
      },
      colors: {
        ghost: {
          50: '#e7f7f1',
          100: '#c0ead9',
          500: '#16a34a',
          700: '#0f6b30'
        }
      }
    }
  },
  plugins: []
};
