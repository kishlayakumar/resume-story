import { redirect } from 'next/navigation';

/** The app opens on its home; there is no splash page in front of it. */
export default function Home() {
  redirect('/dashboard');
}
