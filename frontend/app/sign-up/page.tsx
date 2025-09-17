// app/sign-up/page.tsx
'use client';

import { SignUp } from '@clerk/nextjs';

export default function SignUpPage() {
  return (
    <div style={{ display: 'flex', justifyContent: 'center', marginTop: 80 }}>
      <div style={{ width: 420 }}>
        <SignUp routing="path" path="/sign-up" />
      </div>
    </div>
  );
}
