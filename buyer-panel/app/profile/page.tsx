'use client';

import { useRouter } from 'next/navigation';
import { useAppContext } from '../../context/AppContext';
import { ProfileSitesPage } from '../../components/buyer/ProfileSitesPage';
import { HardwareMerchant } from '../../types/buyer';
import { RequireBuyer } from '../../components/buyer/RequireBuyer';

export default function ProfilePage() {
  const router = useRouter();
  const {
    user,
    setUser,
    location,
    setLocation,
    showToast,
    setSelectedMerchant,
    setIsLanguageModalOpen,
    handleLogout,
  } = useAppContext();

  const handleOpenStore = (merchant: HardwareMerchant) => {
    setSelectedMerchant(merchant);
    router.push('/catalog');
  };

  const handleLogoutAndRedirect = () => {
    handleLogout();
    router.push('/');
  };

  return (
    <RequireBuyer><ProfileSitesPage
      user={user}
      location={location}
      onUserChange={setUser}
      onSelectSite={site => {
        setLocation({ address: site.address, pinCode: site.pincode, isServiceable: false, distanceKm: 0 });
        showToast(`Delivery site set to ${site.label}.`);
      }}
      onOpenLanguageModal={() => setIsLanguageModalOpen(true)}
      onLogout={handleLogoutAndRedirect}
      onOpenStore={handleOpenStore}
    /></RequireBuyer>
  );
}
