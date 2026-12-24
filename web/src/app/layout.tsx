import type { Metadata } from "next";
import Link from "next/link";
// 글꼴은 next/font/google 대신 @fontsource 패키지로 직접 포함한다. 2026-12-24 Vercel 빌드 서버에서
// 구글 폰트 CSS를 받아 처리하는 단계가 깨져("next/font/google queries have exactly one entry")
// 글 하나 올릴 때마다 배포가 실패했다 — 로컬 빌드는 정상이라 외부 의존이 원인. 글꼴 파일을
// 패키지에 담아 두면 빌드 중 인터넷에서 아무것도 받지 않는다. 한글 글꼴은 unicode-range로
// 잘게 나뉘어 있어 브라우저는 화면에 나온 글자에 필요한 조각만 내려받는다.
import { AuthStatus } from "@/components/auth-status";
// 본문/UI용 한글 고딕
import "@fontsource/noto-sans-kr/400.css";
import "@fontsource/noto-sans-kr/500.css";
import "@fontsource/noto-sans-kr/700.css";
import "@fontsource/noto-sans-kr/900.css";
// 헤드라인용 한글 세리프 — 에디토리얼(매거진) 톤
import "@fontsource/gowun-batang/400.css";
import "@fontsource/gowun-batang/700.css";
// video-pipeline/compose_video.py가 영상 제목/자막에 쓰는 것과 같은 폰트 — 헤더 워드마크 등 작은 브랜드 터치용
import "@fontsource/black-han-sans/400.css";
import "@fontsource/geist-mono/400.css";
import "./globals.css";

const SITE_TITLE = "한끼정답 — 맞춤 식단 & 건강정보";
const SITE_DESCRIPTION = "오늘 뭐 먹지 고민될 때, 내 목표와 활동량에 맞춘 하루 식단 목표를 30초 만에 확인하세요.";

export const metadata: Metadata = {
  metadataBase: new URL("https://hankki-nine.vercel.app"),
  title: SITE_TITLE,
  description: SITE_DESCRIPTION,
  openGraph: {
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    siteName: "한끼정답",
    locale: "ko_KR",
    type: "website",
    images: ["/hero-meal.jpg"],
  },
  twitter: {
    card: "summary_large_image",
    title: SITE_TITLE,
    description: SITE_DESCRIPTION,
    images: ["/hero-meal.jpg"],
  },
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="ko"
      className="h-full antialiased"
    >
      <body className="min-h-full flex flex-col">
        {/* deploy-check-20260904-2-public-repo */}
        <header className="flex items-center justify-between border-b px-6 py-4">
          <Link href="/" className="font-brand text-base tracking-tight text-brand">
            한끼정답
          </Link>
          <AuthStatus />
        </header>
        {children}
      </body>
    </html>
  );
}
