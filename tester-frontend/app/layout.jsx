import { Inter } from 'next/font/google';
import BackendOfflineOverlay from './components/BackendOfflineOverlay';
import Sidebar from './components/NavBar';
import Providers from './components/Providers';
import StationLockBanner from './components/StationLockBanner';
import TitleSync from './components/TitleSync';
import { ConnectionProvider } from './contexts/ConnectionContext';
import './globals.css';

const inter = Inter({
    subsets: ['latin'],
    weight: ['300', '400', '500', '600', '700', '800'],
    display: 'swap',
});

export const metadata = {
    title: 'HiL Framework',
    description: 'HiL Testing Framework',
    icons: { icon: '/icon.svg' },
};

export default function RootLayout({ children }) {
    return (
        <html lang="en">
            <body className={inter.className}>
                <Providers>
                    <ConnectionProvider>
                        <TitleSync />
                        <BackendOfflineOverlay />
                        <div className="flex h-screen overflow-hidden">
                            <Sidebar />
                            <div className="flex-1 overflow-y-auto min-w-0">
                                <StationLockBanner />
                                {children}
                            </div>
                        </div>
                    </ConnectionProvider>
                </Providers>
            </body>
        </html>
    );
}
