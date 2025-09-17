// app/sign-in/page.tsx
'use client';

import { SignIn } from '@clerk/nextjs';

export default function SignInPage() {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', marginTop: 80 }}>
      <div style={{ width: 420 }}>
        <SignIn routing="path" path="/sign-in" />
      </div>
    </div>
  );
}
