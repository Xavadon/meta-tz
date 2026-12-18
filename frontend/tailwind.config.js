/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{js,ts,jsx,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      colors: {
        surface: {
          900: '#0b0e14',
          800: '#121722',
          700: '#1a2232',
          600: '#243047',
        },
      },
    },
  },
  plugins: [],
}
