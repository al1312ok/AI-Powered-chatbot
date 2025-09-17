'use client';

import { SignedIn, SignedOut, SignInButton, SignUpButton, UserButton } from '@clerk/nextjs';

export default function Header() {
  return (
    <header className="px-4 py-3 border-b border-gray-800 bg-black/90 text-white flex justify-between items-center">
      <div className="font-semibold">AI Document Assistant</div>

      <div className="flex items-center gap-3">
        <SignedOut>
          <SignInButton>
            <button className="text-sm px-3 py-1 rounded-md border border-gray-700">Sign in</button>
          </SignInButton>
          <SignUpButton>
            <button className="bg-[#6c47ff] text-white rounded-full font-medium text-sm h-10 px-4">
              Sign up
            </button>
          </SignUpButton>
        </SignedOut>

        <SignedIn>
          <UserButton afterSignOutUrl="/" />
        </SignedIn>
      </div>
    </header>
  );
}
